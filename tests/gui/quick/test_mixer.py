"""The mixer's window: a stream against a fake sound server, and a channel through a fake daemon."""

import asyncio
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QGuiApplication, QWheelEvent
from PyQt6.QtQuick import QQuickItem
from pytestqt.qtbot import QtBot

from tests.support.gui import FakeLiveDaemon, strip_state
from tests.support.media import FakePlayers
from tests.support.quick import MOUSE, Ui
from xtouch_daemon.audio.media import Player
from xtouch_daemon.audio.model import AudioState, Card, Device, Direction, Port, Profile, Stream
from xtouch_daemon.gui.domain import boost_file
from xtouch_daemon.gui.domain.mixer import DaemonView, Section
from xtouch_daemon.gui.domain.tokens import Motion
from xtouch_daemon.gui.quick.engine import make_engine
from xtouch_daemon.gui.quick.mixer.app import close_mixer_window, load_mixer_window
from xtouch_daemon.gui.quick.mixer.backend import EDITOR, Mixer, MixerDeps
from xtouch_daemon.gui.quick.theme import Theme
from xtouch_daemon.live.messages import Act, ButtonView, ChannelView, Snapshot

AUDIO = AudioState(
    outputs=(
        Device(
            "speaker",
            "Speaker",
            Direction.OUTPUT,
            50,
            False,
            True,
            balance=0.0,
            ports=(Port("line", "Line out"), Port("phones", "Headphones")),
            port="line",
        ),
    ),
    streams=(Stream(1, "Firefox", "firefox", 72, False, False, 0.0, sink="speaker", media="YouTube"),),
    cards=(Card("onboard", "analog", (Profile("analog", "Analog Stereo"), Profile("hdmi", "HDMI"))),),
    default_output="speaker",
)


class FakeSoundServer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.push: Callable[[AudioState], None] = lambda state: None
        """Sends another state, as the sound server would."""

    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        self.push = on_state
        on_state(AUDIO)
        await asyncio.Event().wait()

    def set_hide_streams(self, hide: str) -> None:
        self.calls.append(("set_hide_streams", (hide,)))

    def __getattr__(self, name: str) -> Callable[..., Any]:
        async def call(*args: Any) -> None:
            self.calls.append((name, args))

        return call


MakeMixer = Callable[..., Ui]


async def no_capture(*args: Any) -> None:
    """The meters capture nothing: no `pw-record` on the machine of the test."""
    await asyncio.Event().wait()


@pytest.fixture
def make_mixer(qtbot: QtBot, tmp_path: Path) -> Iterator[MakeMixer]:
    made: list[tuple[Ui, Mixer]] = []
    mistakes: list[str] = []

    def make(sound: FakeSoundServer, socket: Path | None = None, **deps: Any) -> Ui:
        deps.setdefault("capturer", no_capture)
        mixer = Mixer(MixerDeps(lambda: sound, socket or tmp_path / "no-daemon.sock", **deps))  # pyright: ignore[reportArgumentType]
        engine = make_engine(Theme())
        window = load_mixer_window(mixer, engine)
        engine.warnings.connect(
            lambda warnings: mistakes.extend(w.toString() for w in warnings if "Error" in w.toString())
        )
        window.resize(1200, 700)
        window.show()
        qtbot.waitExposed(window)
        mixer.start()
        ui = Ui(qtbot, mixer, engine, window)  # pyright: ignore[reportArgumentType]
        made.append((ui, mixer))
        return ui

    yield make
    for ui, mixer in made:
        close_mixer_window(ui.engine, mixer)
    QGuiApplication.processEvents()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert not mistakes, "\n".join(mistakes)


def inside(item: QQuickItem, name: str) -> QQuickItem:
    stack = list(item.childItems())
    while stack:
        child = stack.pop()
        if child.objectName() == name:
            return child
        stack.extend(child.childItems())
    raise AssertionError(f"no {name!r} in {item.objectName()!r}")


def volumes(sound: FakeSoundServer) -> list[int]:
    return [args[1] for name, args in sound.calls if name == "set_stream_volume"]


NO_KEYS = Qt.KeyboardModifier.NoModifier


def wheel(
    ui: Ui, item: QQuickItem, notches: int, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier
) -> None:
    point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    global_point = ui.window.mapToGlobal(point)
    event = QWheelEvent(
        point,
        global_point,
        QPoint(),
        QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QGuiApplication.sendEvent(ui.window, event)
    ui.settle()


def test_a_stream_shows_as_a_row_its_mute_and_volume_bar_reach_the_sound_server(make_mixer: MakeMixer):
    sound = FakeSoundServer()
    players = FakePlayers(Player("org.mpris.MediaPlayer2.firefox.instance1", None))
    ui = make_mixer(sound, players=lambda: players)

    row = ui.item("strip_s:1")
    assert inside(row, "volume").property("text") == "72 %"
    ui.click(inside(row, "mute"))
    ui.wait_until(lambda: ("set_stream_mute", (1, True)) in sound.calls)
    # its icon plays or pauses its media player
    ui.click(inside(row, "fold"))
    ui.wait_until(lambda: players.calls == [("play_pause", "firefox")])

    # the sound server of the test doesn't answer: the bar stays at 72 %, each change starts there
    bar = inside(row, "slider")
    ui.click(bar)
    assert volumes(sound) == []  # a click alone changes nothing
    # the mixer writes the newest volume only: one change at a time
    for change, expected in [
        (lambda: ui.key(Qt.Key.Key_Up), 75),
        (lambda: wheel(ui, bar, -1), 70),
        (lambda: wheel(ui, bar, -1, Qt.KeyboardModifier.ShiftModifier), 71),
        (lambda: ui.key(Qt.Key.Key_PageDown), 70),
    ]:
        change()
        ui.wait_until(lambda expected=expected: volumes(sound)[-1:] == [expected])

    # a drag (anywhere on the bar) by 18 % of its width moves from 72 % to 99 %, and snaps to 100 %
    start = bar.mapToScene(QPointF(2, bar.height() / 2)).toPoint()
    MOUSE.mousePress(ui.window, Qt.MouseButton.LeftButton, NO_KEYS, start)
    for share in (0.1, 0.18, 0.18):
        MOUSE.mouseMove(ui.window, start + QPoint(round(bar.width() * share), 0))
    MOUSE.mouseRelease(ui.window, Qt.MouseButton.LeftButton, NO_KEYS, start + QPoint(round(bar.width() * 0.18), 0))
    ui.wait_until(lambda: volumes(sound)[-1] == 100)

    ui.click(inside(row, "details"))
    assert ui.text("decibels") == "72 % · −8.6 dB"
    assert inside(row, "volume_db").property("text") == "−8.6 dB"


def test_a_choice_of_a_channel_goes_to_the_daemon(make_mixer: MakeMixer, live_daemon: FakeLiveDaemon):
    ui = make_mixer(FakeSoundServer(), live_daemon.path)
    ui.wait_until(lambda: bool(live_daemon.clients))
    channel = ChannelView("main", ("Speaker", "Buds"), ("Speaker", "Buds"), "Speaker", kind="output", volume=50)
    live_daemon.send(Snapshot("x", True, True, None, (), features=("act",), channels=(channel,)))

    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    route = inside(ui.item("strip_c:main"), "route")
    assert route.property("currentText") == "Speaker"
    mixer.pickRoute("c:main", 0)  # the current one: nothing to do
    mixer.pickRoute("c:main", 1)

    ui.wait_until(lambda: Act("channel:main", "choose", {"choice": "Buds"}) in live_daemon.requests)

    # under the channel: a row per choice; its Default check switches the channel to it
    live_daemon.requests.clear()
    tree = replace(channel, devices=("speaker",), name="Main", choice_devices=("speaker", ""))
    live_daemon.send(Snapshot("x", True, True, None, (), features=("act",), channels=(tree,)))
    ui.click(inside(ui.item("strip_x:main:Buds"), "default"))
    ui.wait_until(lambda: Act("channel:main", "choose", {"choice": "Buds"}) in live_daemon.requests)


def test_a_custom_channel_sets_its_value_and_presses_its_buttons_through_the_daemon(
    make_mixer: MakeMixer, live_daemon: FakeLiveDaemon
):
    ui = make_mixer(FakeSoundServer(), live_daemon.path)
    ui.wait_until(lambda: bool(live_daemon.clients))
    screen = ChannelView(
        "screen",
        kind="custom",
        name="Left",
        value=0.79,
        value_min=0.3,
        value_max=1.0,
        value_text="79%",
        value_format="{value:.0%}",
        level=0.5,
        description="Brightness of the left screen",
        buttons=(ButtonView("mute", "Runs a program of your own.", "on", "Black"),),
    )
    live_daemon.send(Snapshot("x", True, True, None, (), features=("act", "mix", "custom"), channels=(screen,)))

    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    row = ui.item("strip_c:screen")
    assert ui.value(row, "row")["volume"] == 70  # of its range
    assert ui.value(row, "row")["subtitle"] == "Brightness of the left screen"
    assert inside(row, "volume").property("text") == "79%"
    # its bar writes a place in its own units and format, not a volume in decibels: half of 0.3 to 1.0
    assert inside(row, "slider").property("scale").text(50.0) == "65%"
    assert mixer.levels["c:screen"] > 0
    mixer.setVolume("c:screen", 50)
    ui.wait_until(lambda: Act("channel:screen", "value", {"value": 0.65}) in live_daemon.requests)
    assert inside(row, "press_mute").property("text") == "Black"
    ui.click(inside(row, "press_mute"))
    ui.wait_until(lambda: Act("channel:screen", "press", {"button": "mute"}) in live_daemon.requests)


def test_with_channels_their_streams_stand_under_them_fold_and_the_mouse_dims_the_rest(
    make_mixer: MakeMixer, live_daemon: FakeLiveDaemon
):
    sound = FakeSoundServer()
    ui = make_mixer(sound, live_daemon.path)
    ui.wait_until(lambda: bool(live_daemon.clients))
    browser = ChannelView("browser", kind="apps", label="Browser", color="blue", volume=72, streams=(1,))
    live_daemon.send(Snapshot("x", True, True, None, (), features=("act", "mix"), channels=(browser,)))

    channel = ui.item("strip_c:browser")
    stream = ui.item("strip_s:1")
    assert ui.value(stream, "row")["tree"] == "last"
    # the mouse rests on the color bar of the channel: the output dims, its stream doesn't
    MOUSE.mouseMove(ui.window, ui.center(inside(channel, "accent")))
    ui.wait_until(lambda: ui.item("strip_o:speaker").opacity() < 1)
    assert stream.opacity() == 1

    # its stream ends: the row stays under the channel, its badge says why and how long
    sound.push(replace(AUDIO, streams=()))
    held = ui.item("strip_a:Firefox")
    assert ui.value(held, "row")["tree"] == "last"
    assert inside(held, "hold_badge").property("text").startswith("Ended · ")

    ui.click(inside(channel, "fold"))
    # the model, not the item: without motion a ListView may keep the delegate of a row that went
    assert "a:Firefox" not in ui.app.strips.keys()  # noqa: SIM118  # pyright: ignore[reportAttributeAccessIssue]
    assert "browser" in Mixer(MixerDeps(None, Path("/nonexistent"))).settings.folded


def test_the_editor_opens_from_the_mixer(make_mixer: MakeMixer):
    started: list[list[str]] = []
    ui = make_mixer(FakeSoundServer(), spawn=started.append)

    ui.click("editor")

    assert started == [EDITOR]


def test_a_dropped_stream_plays_there_the_details_change_the_output_and_a_folded_section_stays_folded(
    make_mixer: MakeMixer, tmp_path: Path
):
    sound = FakeSoundServer()
    config = tmp_path / "config.toml"
    ui = make_mixer(sound, config_path=lambda: config)
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    ui.item("strip_s:1")

    assert not mixer.canDrop("o:speaker", "s:1")
    mixer.drop("s:1", "o:speaker")
    ui.wait_until(lambda: ("move_stream", (1, "speaker")) in sound.calls)

    # the details of the output: its balance (a volume bar too, its notch in the middle) and its port
    ui.click(inside(ui.item("strip_o:speaker"), "details"))
    ui.click(ui.item("balance"))
    ui.key(Qt.Key.Key_Home)
    ui.wait_until(lambda: ("set_device_balance", (Direction.OUTPUT, "speaker", -1.0)) in sound.calls)
    mixer.pickIndex("o:speaker", "port", 1)
    ui.wait_until(lambda: ("set_device_port", (Direction.OUTPUT, "speaker", "phones")) in sound.calls)
    # the sound cards: the last section, a row per card, whose dropdown switches its profile
    assert inside(ui.item("strip_k:onboard"), "profile").property("currentIndex") == 0
    mixer.pickIndex("k:onboard", "profile", 1)
    ui.wait_until(lambda: ("set_card_profile", ("onboard", "hdmi")) in sound.calls)
    # its boost, saved in the file also without a daemon, which the details say
    assert ui.item("boost").property("value") == 0
    assert ui.item("boost_note").property("visible")
    # the + of the box, as a user clicks it
    box = ui.item("boost")
    ui.click(box, at=QPointF(box.width() - 12, box.height() / 2))
    ui.wait_until(lambda: mixer.boost_writer is not None and mixer.boost_writer.waiting)
    mixer.setBoost("o:speaker", 4)
    ui.wait_until(lambda: ui.item("boost").property("value") == 4)
    assert mixer.boost_writer is not None
    mixer.boost_writer.flush()
    assert boost_file.read(config)[Direction.OUTPUT] == {"speaker": 4}

    # a click on the heading folds the section: the heading stays, with the names of its rows
    ui.click(ui.item("heading_playback"))
    ui.wait_until(lambda: ui.grab() is not None and ui.find("strip_s:1") is None)
    assert inside(ui.item("section_playback"), "summary").property("visible")
    assert Section.PLAYBACK in Mixer(MixerDeps(None, Path("/nonexistent"))).settings.collapsed


def test_a_stream_that_went_stays_a_while_and_its_next_stream_gets_the_mute_set_meanwhile(make_mixer: MakeMixer):
    sound = FakeSoundServer()
    ui = make_mixer(sound)
    ui.item("strip_s:1")

    sound.push(replace(AUDIO, streams=()))
    row = ui.item("strip_a:Firefox")
    assert inside(row, "hold_badge").property("text").startswith("Ended · ")
    ui.click(inside(row, "mute"))

    sound.push(replace(AUDIO, streams=(Stream(2, "Firefox", "firefox", 72, False, False),)))
    ui.wait_until(lambda: ("set_stream_mute", (2, True)) in sound.calls)
    ui.item("strip_s:2")
    # the model, not the item: without motion a ListView may keep the delegate of a row that went
    assert "a:Firefox" not in ui.app.strips.keys()  # noqa: SIM118  # pyright: ignore[reportAttributeAccessIssue]


def test_outputs_that_change_channel_or_come_back_while_rows_move_stay_whole(
    make_mixer: MakeMixer, monkeypatch: pytest.MonkeyPatch
):
    # with motion: a row that came back (fading in) and moved at once used to stay faded, an empty gap
    monkeypatch.setattr(Motion, "enabled", True)
    sound = FakeSoundServer()
    ui = make_mixer(sound)
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    buds = Device("buds", "Buds", Direction.OUTPUT, 40, False, False)
    audio = replace(AUDIO, outputs=(*AUDIO.outputs, buds))
    main = ChannelView("main", ("Speaker", "Buds"), ("Speaker", "Buds"), "Speaker", kind="output", volume=50)

    def main_on(device: str) -> DaemonView:
        return DaemonView((replace(main, devices=(device,)),), mixes=True, acts=True)

    sound.push(audio)
    for _ in range(3):
        mixer._daemon_changed(main_on("buds"))  # pyright: ignore[reportPrivateUsage]
        ui.qtbot.wait(20)
        sound.push(replace(audio, outputs=(buds,)))  # the card switches its profile: the speaker goes
        ui.qtbot.wait(20)
        sound.push(audio)
        mixer._daemon_changed(main_on("speaker"))  # pyright: ignore[reportPrivateUsage]
        ui.qtbot.wait(20)
    ui.qtbot.wait(Motion.RESIZE * 3)

    keys = [key for key, row in mixer._strips.rows if not row["header"]]  # pyright: ignore[reportPrivateUsage]
    assert keys == ["c:main", "o:speaker", "s:1", "o:buds", "k:onboard"]
    for key in keys:
        holder = ui.item(f"strip_{key}").parentItem().parentItem()  # pyright: ignore[reportOptionalMemberAccess]
        assert (holder.opacity(), holder.height() > 0) == (1.0, True), key


def test_a_volume_set_on_a_choice_that_isnt_there_goes_to_its_output_when_it_comes(make_mixer: MakeMixer):
    sound = FakeSoundServer()
    ui = make_mixer(sound)
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    main = ChannelView(
        "main", ("Speaker", "Buds"), ("Speaker", "Buds"), "Speaker", kind="output", volume=50, devices=("speaker",)
    )
    mixer._daemon_changed(DaemonView((replace(main, choice_devices=("speaker", "")),), mixes=True, acts=True))  # pyright: ignore[reportPrivateUsage]
    ui.item("strip_x:main:Buds")

    mixer.setVolume("x:main:Buds", 30)
    ui.wait_until(lambda: ui.value(ui.item("strip_x:main:Buds"), "row")["volume"] == 30)
    buds = Device("buds", "Buds", Direction.OUTPUT, 70, False, False)
    sound.push(replace(AUDIO, outputs=(*AUDIO.outputs, buds)))
    mixer._daemon_changed(DaemonView((replace(main, choice_devices=("speaker", "buds")),), mixes=True, acts=True))  # pyright: ignore[reportPrivateUsage]

    ui.wait_until(lambda: ("set_device_volume", (Direction.OUTPUT, "buds", 30)) in sound.calls)


def test_the_boost_of_a_choice_goes_to_its_output(make_mixer: MakeMixer, tmp_path: Path):
    config = tmp_path / "config.toml"
    ui = make_mixer(FakeSoundServer(), config_path=lambda: config)
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    main = ChannelView("main", ("Speaker",), ("Speaker",), "Speaker", kind="output", volume=50, devices=("speaker",))
    mixer._daemon_changed(DaemonView((replace(main, choice_devices=("speaker",)),), mixes=True, acts=True))  # pyright: ignore[reportPrivateUsage]
    ui.item("strip_x:main:Speaker")

    mixer.setBoost("x:main:Speaker", 6)
    assert mixer.boost_writer is not None
    mixer.boost_writer.flush()

    assert boost_file.read(config)[Direction.OUTPUT] == {"speaker": 6}


def test_even_loudness_of_a_channel_without_it_goes_into_the_file(make_mixer: MakeMixer, tmp_path: Path):
    config = tmp_path / "config.toml"
    config.write_text('[channel.telegram]\ntype = "apps"\nmatch = ["telegram"]\nlabel = "Telegrm"\n')
    ui = make_mixer(FakeSoundServer(), config_path=lambda: config)
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    telegram = ChannelView("telegram", (), (), "", kind="apps", volume=50)
    mixer._daemon_changed(DaemonView((telegram,), mixes=True, acts=True))  # pyright: ignore[reportPrivateUsage]
    row = ui.value(ui.item("strip_c:telegram"), "row")
    assert (row["hasLoudness"], row["loudnessInFile"], row["loudness"]) == (True, False, False)

    mixer.toggleLoudness("c:telegram")

    assert 'loudness = "on"' in config.read_text()


def test_a_new_zoom_is_the_guis_and_starts_the_window_again(make_mixer: MakeMixer):
    from xtouch_daemon.gui.quick.settings import load_zoom

    ui = make_mixer(FakeSoundServer())
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]

    ui.click("zoom_in")

    assert (mixer.rezoom, load_zoom()) == (1.1, 1.1)
    ui.wait_until(lambda: not ui.window.isVisible())


def test_the_smallest_window_has_room_for_the_zoom_in_percent(make_mixer: MakeMixer):
    ui = make_mixer(FakeSoundServer())
    ui.window.resize(ui.window.minimumWidth(), 700)
    ui.settle()

    assert ui.shows("zoom")
    assert ui.text("zoom") == "100 %"
    last = ui.item("editor")
    assert last.mapToScene(QPointF(last.width(), 0)).x() <= ui.window.width()


@pytest.mark.parametrize("width", [620, 400])
def test_the_list_of_a_dropdown_near_the_edge_opens_inside_the_window(make_mixer: MakeMixer, width: int):
    longest = "Digital Surround 5.1 (HDMI 2) Output + Analog Stereo Input"
    profiles = (Profile("analog", "Analog Stereo Duplex"), Profile("hdmi", longest))
    sound = FakeSoundServer()
    ui = make_mixer(sound)
    ui.window.resize(width, 700)
    ui.item("strip_k:onboard")
    sound.push(replace(AUDIO, cards=(Card("onboard", "analog", profiles),)))
    ui.wait_until(lambda: len(inside(ui.item("strip_k:onboard"), "profile").property("model")) == len(profiles))
    ui.settle()

    ui.click(inside(ui.item("strip_k:onboard"), "profile"))

    entries = ui.item("combo_list")
    left = entries.mapToScene(QPointF(0, 0)).x()
    assert left >= 0
    assert left + entries.width() <= ui.window.width()
    # where the window has room for it, the longest entry shows as a whole
    assert entries.width() >= min(entries.implicitWidth(), width - 40)


def test_a_strip_in_view_is_metered_while_the_daemon_tells_its_state_again_and_again(
    make_mixer: MakeMixer, live_daemon: FakeLiveDaemon
):
    # the daemon sends its state many times a second (its meters move): the meters of the mixer still start
    captured: list[str | None] = []

    async def loud(target: Any, feed: Callable[[float], None], playing: Any, gain: Any) -> None:
        captured.append(target.node)
        while True:
            feed(0.5)
            await asyncio.sleep(0.02)

    ui = make_mixer(FakeSoundServer(), live_daemon.path, capturer=loud)
    ui.wait_until(lambda: bool(live_daemon.clients))
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    strip = ui.item("strip_s:1")
    live_daemon.send(Snapshot("x", True, True, None, (strip_state(),), features=("act",)))

    for meter in range(1, 30):
        live_daemon.send(Snapshot("x", True, True, None, (strip_state(meter=meter % 8),), features=("act",)))
        ui.qtbot.wait(50)
        if mixer.levels.get("s:1", 0) > 0:
            break
    assert mixer.levels.get("s:1", 0) > 0

    assert "1" in captured
    # the row stays the same item while the meters move: the mouse on it stays
    assert strip == ui.item("strip_s:1")


def test_a_change_of_a_channel_that_the_daemon_cant_take_says_why(qtbot: QtBot, tmp_path: Path):
    from xtouch_daemon.gui.domain.mixer import DaemonView
    from xtouch_daemon.gui.quick.mixer.link import NO_DAEMON, OLD_DAEMON, DaemonLink

    link = DaemonLink(tmp_path / "no-daemon.sock")
    said: list[str] = []
    link.failed.connect(said.append)
    volume, choose = Act("channel:main", "volume", {"volume": 40}), Act("channel:main", "choose", {"choice": "Buds"})

    link.act(volume)  # no daemon
    link.view = DaemonView(channels=(), acts=True)  # a daemon of before `mix`: choices, no volumes
    link.act(volume)
    link.view = DaemonView(channels=(), acts=False)
    link.act(choose)
    link.view = DaemonView(channels=(), acts=True, mixes=True)
    link.act(choose)  # the socket is gone: it can't send

    assert said == [NO_DAEMON, OLD_DAEMON, OLD_DAEMON, NO_DAEMON]


def test_settings_and_keys_open_with_f1_and_a_stream_follows_the_default_or_sets_each_channel(make_mixer: MakeMixer):
    sound = FakeSoundServer()
    ui = make_mixer(sound)
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    ui.item("strip_s:1")
    stereo = replace(AUDIO.streams[0], pinned=True, channels=(0.72, 0.72), positions=("front-left", "front-right"))
    sound.push(replace(AUDIO, streams=(stereo,)))

    # pinned to the speaker: "Default" lets it follow the default output again
    route = inside(ui.item("strip_s:1"), "route")
    ui.wait_until(lambda: inside(route, "pinned").property("visible"))
    assert route.property("currentText") == "Speaker"
    mixer.pickRoute("s:1", 0)
    ui.wait_until(lambda: ("follow_default_stream", (1,)) in sound.calls)

    # unlocked, a bar per channel: the right one alone
    ui.click(inside(ui.item("strip_s:1"), "details"))
    ui.click(ui.item("channels_lock"))
    ui.click(ui.item("channel_1"))
    ui.key(Qt.Key.Key_Home)
    ui.wait_until(lambda: ("set_stream_channels", (1, (0.72, 0.0))) in sound.calls)
    assert "app:Firefox" in Mixer(MixerDeps(None, Path("/nonexistent"))).settings.unlocked

    # F1: the settings; without volumes above 100 %, the bar ends at 100 %
    ui.key(Qt.Key.Key_F1)
    ui.click(ui.item("above_unity"))
    ui.wait_until(lambda: inside(ui.item("strip_s:1"), "slider").property("scale").property("maximum") == 100)
    assert not Mixer(MixerDeps(None, Path("/nonexistent"))).settings.above_unity
