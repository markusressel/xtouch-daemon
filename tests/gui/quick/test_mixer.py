"""The mixer's window: a stream against a fake sound server, and a channel through a fake daemon."""

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from PyQt6.QtCore import QCoreApplication, QEvent
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQuick import QQuickItem
from pytestqt.qtbot import QtBot

from tests.support.gui import FakeLiveDaemon, strip_state
from tests.support.quick import Ui
from xtouch_daemon.audio.model import AudioState, Device, Direction, Stream
from xtouch_daemon.gui.quick.engine import make_engine
from xtouch_daemon.gui.quick.mixer.app import close_mixer_window, load_mixer_window
from xtouch_daemon.gui.quick.mixer.backend import EDITOR, Mixer, MixerDeps
from xtouch_daemon.gui.quick.theme import Theme
from xtouch_daemon.live.messages import Act, ChannelView, Snapshot

AUDIO = AudioState(
    outputs=(Device("speaker", "Speaker", Direction.OUTPUT, 50, False, True),),
    streams=(Stream(1, "Firefox", "firefox", 72, False, False, 0.0, sink="speaker", media="YouTube"),),
    default_output="speaker",
)


class FakeSoundServer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        on_state(AUDIO)
        await asyncio.Event().wait()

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


def test_a_stream_shows_as_a_strip_and_its_mute_and_the_wheel_reach_the_sound_server(make_mixer: MakeMixer):
    sound = FakeSoundServer()
    ui = make_mixer(sound)

    strip = ui.item("strip_s:1")
    assert inside(strip, "volume").property("text") == "72 %"
    ui.click(inside(strip, "mute"))
    ui.wait_until(lambda: ("set_stream_mute", (1, True)) in sound.calls)

    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    mixer.stepVolume("s:1", -3)
    ui.wait_until(lambda: ("set_stream_volume", (1, 66)) in sound.calls)


def test_a_choice_of_a_channel_goes_to_the_daemon(make_mixer: MakeMixer, live_daemon: FakeLiveDaemon):
    ui = make_mixer(FakeSoundServer(), live_daemon.path)
    ui.wait_until(lambda: bool(live_daemon.clients))
    channel = ChannelView("main", ("Speaker", "Buds"), ("Speaker", "Buds"), "Speaker", kind="output", volume=50)
    live_daemon.send(Snapshot("x", True, True, None, (), features=("act",), channels=(channel,)))

    ui.click(inside(ui.item("strip_c:main"), "choice_Buds"))

    ui.wait_until(lambda: Act("channel:main", "choose", {"choice": "Buds"}) in live_daemon.requests)


def test_the_editor_opens_from_the_mixer(make_mixer: MakeMixer):
    started: list[list[str]] = []
    ui = make_mixer(FakeSoundServer(), spawn=started.append)

    ui.click("editor")

    assert started == [EDITOR]


def test_a_stream_dropped_onto_an_output_plays_there_and_a_hidden_section_stays_hidden(make_mixer: MakeMixer):
    sound = FakeSoundServer()
    ui = make_mixer(sound)
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]
    ui.item("strip_s:1")

    assert not mixer.canDrop("o:speaker", "s:1")
    mixer.drop("s:1", "o:speaker")
    ui.wait_until(lambda: ("move_stream", (1, "speaker")) in sound.calls)

    mixer.toggleSection("playback")
    ui.wait_until(lambda: ui.grab() is not None and ui.find("strip_s:1") is None)
    assert Mixer(MixerDeps(None, Path("/nonexistent"))).sections[1]["checked"] is False


def test_a_new_zoom_is_the_guis_and_starts_the_window_again(make_mixer: MakeMixer):
    from xtouch_daemon.gui.quick.settings import load_zoom

    ui = make_mixer(FakeSoundServer())
    mixer: Mixer = ui.app  # pyright: ignore[reportAssignmentType]

    ui.click("zoom_in")

    assert (mixer.rezoom, load_zoom()) == (1.1, 1.1)
    ui.wait_until(lambda: not ui.window.isVisible())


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
    tile = ui.item("tile_1")

    for meter in range(1, 30):
        live_daemon.send(Snapshot("x", True, True, None, (strip_state(meter=meter % 8),), features=("act",)))
        ui.qtbot.wait(50)
        if mixer.levels.get("s:1", 0) > 0:
            break
    assert mixer.levels.get("s:1", 0) > 0

    assert "1" in captured
    # the strip and the tile of the control surface stay the same items while their meters move: the mouse stays
    assert (strip, tile) == (ui.item("strip_s:1"), ui.item("tile_1"))
