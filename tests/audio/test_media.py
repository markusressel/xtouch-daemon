import asyncio
import os
import subprocess
from collections.abc import AsyncIterator, Callable, Iterator
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from dbus_fast import DBusError, Message, MessageType, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.constants import PropertyAccess
from dbus_fast.service import ServiceInterface, dbus_property, method

from tests.support.audio import FakeBackend, stream
from tests.support.hardware import RecordingSurface
from tests.support.media import FakePlayers
from tests.support.strips import ID
from tests.support.tasks import settle
from xtouch_daemon.audio.media import CALL_TIMEOUT, MediaCommandError, MprisPlayers, Player, player_of
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.hardware.protocol import Color, RingMode
from xtouch_daemon.strips import knobs
from xtouch_daemon.strips.apps import AppGroupStrip
from xtouch_daemon.strips.base import Look, StripEnv

# -- which player plays the streams ---------------------------------------------------------------------------------


def parents(tree: dict[int, int]) -> Callable[[int], int | None]:
    return tree.get


def test_a_player_is_found_by_the_process_or_the_name():
    brave = Player("org.mpris.MediaPlayer2.brave.instance100", 100)
    spotify = Player("org.mpris.MediaPlayer2.spotify", 200)
    tree = parents({101: 100, 300: 1})
    assert brave.name == "brave"
    # a child process of the browser plays
    assert player_of([spotify, brave], [stream(1, "Brave", "brave", pid=101)], tree) == brave
    # by name: the process is unknown, or none of a player
    assert player_of([brave, spotify], [stream(2, "Spotify", "spotify")], tree) == spotify
    assert player_of([brave, spotify], [stream(2, "spotify", "x", pid=300)], tree) == spotify
    assert player_of([brave], [stream(3, "mpv", "mpv", pid=300)], tree) is None
    # a playing stream first
    streams = [stream(1, "Spotify", "spotify", corked=True), stream(2, "Brave", "brave", pid=101)]
    assert player_of([spotify, brave], streams, tree) == brave


# -- the session bus ------------------------------------------------------------------------------------------------


@pytest.fixture
def bus_address() -> Iterator[str]:
    """A bus of its own, so the tests don't see the players of the machine they run on."""
    daemon = subprocess.Popen(
        ["dbus-daemon", "--session", "--nofork", "--print-address=1"], stdout=subprocess.PIPE, text=True
    )
    assert daemon.stdout is not None
    address = daemon.stdout.readline().strip()
    yield address
    daemon.terminate()
    daemon.wait()
    daemon.stdout.close()


class Player2(ServiceInterface):
    """The parts of the MPRIS player interface the daemon uses."""

    def __init__(self, length: int | None, position: int | None = 30_000_000) -> None:
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.calls: list[object] = []
        self.length = length
        self.position = position
        self.status: str | None = "Playing"
        """None: the player does not tell."""

    @method()
    def PlayPause(self) -> None:
        self.calls.append("PlayPause")

    @method()
    def Seek(self, offset: "x") -> None:  # type: ignore[valid-type]  # noqa: F821, UP037
        self.calls.append(("Seek", offset))

    @dbus_property(access=PropertyAccess.READ)
    def Position(self) -> "x":  # type: ignore[valid-type]  # noqa: F821, UP037
        if self.position is None:
            raise DBusError("org.freedesktop.DBus.Error.NotSupported", "no position")
        return self.position

    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":  # type: ignore[valid-type]  # noqa: F821, UP037
        if self.status is None:
            raise DBusError("org.freedesktop.DBus.Error.NotSupported", "no status")
        return self.status

    @dbus_property(access=PropertyAccess.READ)
    def Metadata(self) -> "a{sv}":  # type: ignore[valid-type]  # noqa: F722
        return {} if self.length is None else {"mpris:length": Variant("x", self.length)}


@pytest_asyncio.fixture
async def players(bus_address: str) -> AsyncIterator[MprisPlayers]:
    players = MprisPlayers(lambda: MessageBus(bus_address=bus_address).connect(), interval=0.01)
    task = asyncio.create_task(players.run())
    yield players
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def serve(
    bus_address: str, name: str, length: int | None, position: int | None = 30_000_000
) -> tuple[MessageBus, Player2]:
    bus = await MessageBus(bus_address=bus_address).connect()
    player = Player2(length, position)
    bus.export("/org/mpris/MediaPlayer2", player)
    await bus.request_name(name)
    return bus, player


BUS_TIME = pytest.mark.looptime(False)
"""For the tests with a real bus: its daemon answers in real time."""


async def wait_for(condition: Callable[[], bool]) -> None:
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the condition did not come true")


@BUS_TIME
async def test_players_come_and_go_and_take_commands(bus_address: str, players: MprisPlayers) -> None:
    bus, service = await serve(bus_address, "org.mpris.MediaPlayer2.spotify", 120_000_000)
    other, _ = await serve(bus_address, "org.example.NotAPlayer", None)
    await wait_for(lambda: bool(players.players))

    (player,) = players.players
    assert player == Player("org.mpris.MediaPlayer2.spotify", os.getpid())
    await players.play_pause(player)
    await players.seek(player, -5)
    assert service.calls == ["PlayPause", ("Seek", -5_000_000)]
    assert await players.progress(player) == 0.25
    assert await players.position(player) == 30.0
    assert await players.status(player) == "Playing"

    bus.disconnect()
    other.disconnect()
    await wait_for(lambda: not players.players)
    with pytest.raises(MediaCommandError, match=r"PlayPause: org\.freedesktop\.DBus\.Error\.ServiceUnknown"):
        await players.play_pause(player)


class FrozenBus:
    """A session bus with two players, one of which never answers (a frozen browser)."""

    FROZEN = "org.mpris.MediaPlayer2.brave"
    SPOTIFY = "org.mpris.MediaPlayer2.spotify"

    async def call(self, message: Message) -> Any:
        if message.destination == self.FROZEN:
            await asyncio.Event().wait()
        body: list[Any] = {
            "ListNames": [[self.FROZEN, self.SPOTIFY]],
            "GetConnectionUnixProcessID": [None],
            "Get": [Variant("s", "Playing")],
        }[str(message.member)]
        return SimpleNamespace(message_type=MessageType.METHOD_RETURN, body=body)

    def disconnect(self) -> None:
        pass


async def test_a_player_that_does_not_answer_is_skipped() -> None:
    async def connect() -> FrozenBus:
        return FrozenBus()

    players = MprisPlayers(connect, interval=1.0)
    task = asyncio.create_task(players.run())
    await asyncio.sleep(CALL_TIMEOUT + 0.1)
    # the others are there
    spotify = Player(FrozenBus.SPOTIFY, None)
    assert players.playing == {spotify}
    assert len(players.players) == 2

    loop = asyncio.get_running_loop()
    start = loop.time()
    with pytest.raises(MediaCommandError, match="no answer within 2 s"):
        await players.play_pause(Player(FrozenBus.FROZEN, None))
    assert round(loop.time() - start, 6) == CALL_TIMEOUT
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# -- the knob ---------------------------------------------------------------------------------------------------


SPOTIFY = Player("org.mpris.MediaPlayer2.spotify", None)


def browser(surface: RecordingSurface, env: StripEnv, players: FakePlayers | None) -> AppGroupStrip:
    env = StripEnv(env.backend, env.behavior, players=players)
    return AppGroupStrip(surface.strips[0], env, ID, ("spotify",), Look("Music"), encoder="media")


async def test_the_encoder_seeks_and_plays_or_pauses_the_player(
    surface: RecordingSurface, env: StripEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(knobs, "PROGRESS_INTERVAL", 0.01)
    players = FakePlayers(SPOTIFY)
    players.progresses["spotify"] = 0.5
    strip = browser(surface, env, players)
    strip.update(AudioState(streams=(stream(1, "Spotify", "spotify"),)))
    # filled up to how far the track is
    await wait_for(lambda: surface.strips[0].ring == (6, RingMode.WRAP))
    # idle: no track
    strip.update(AudioState())
    await wait_for(lambda: strip.knob.progress is None)  # type: ignore[attr-defined]
    strip.update(AudioState(streams=(stream(1, "Spotify", "spotify"),)))
    await wait_for(lambda: surface.strips[0].ring == (6, RingMode.WRAP))

    players.positions = [65.0]
    strip.on_encoder(-2)
    await settle()
    # where the track is now, for a moment
    assert surface.strips[0].text[1] == "1:05"
    strip.on_encoder_press(True)
    strip.on_encoder_press(False)
    await settle()
    assert players.calls == [("seek", -10.0), ("play_pause", "spotify")]
    # what it becomes
    assert surface.strips[0].text[1] == "paused"
    # paused: the ring blinks
    await wait_for(lambda: surface.strips[0].ring == (0, RingMode.DOT))
    await wait_for(lambda: surface.strips[0].ring == (6, RingMode.WRAP))
    await wait_for(lambda: surface.strips[0].ring == (0, RingMode.DOT))
    strip.on_encoder_press(True)
    await settle()
    assert surface.strips[0].text[1] == "playing"
    await wait_for(lambda: surface.strips[0].ring == (6, RingMode.WRAP))
    # stopped: dark
    players.playback = "Stopped"
    await wait_for(lambda: surface.strips[0].ring == (0, RingMode.DOT))
    # a player that does not tell: it was not playing, and the ring shows the track
    players.silent = True
    await wait_for(lambda: surface.strips[0].ring == (6, RingMode.WRAP))
    strip.on_encoder_press(True)
    await settle()
    assert surface.strips[0].text[1] == "playing"
    players.silent = False

    # turns while a seek is on its way go together into the next one; no position, nothing to show
    players.calls.clear()
    players.gate = asyncio.Event()
    strip._end_notice()
    strip.on_encoder(1)
    await settle()
    strip.on_encoder(1)
    strip.on_encoder(2)
    players.gate.set()
    await settle()
    assert players.calls == [("seek", 5.0), ("seek", 15.0)]
    assert strip.notice is None
    players.gate = None

    # a player that went away
    players.failing = True
    await wait_for(lambda: surface.strips[0].ring == (0, RingMode.DOT))
    strip.close()


async def test_a_player_paused_at_the_end_of_its_track_keeps_the_strip_with_a_dark_ring(
    surface: RecordingSurface, env: StripEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(knobs, "PROGRESS_INTERVAL", 0.01)
    players = FakePlayers(SPOTIFY)
    strip = browser(surface, env, players)
    strip.update(AudioState(streams=(stream(1, "Spotify", "spotify", volume=40),)))
    # Telegram at the end of a video: 169.877 s of 169.918 s, paused
    players.progresses["spotify"] = 169.877 / 169.918
    players.playback = "Paused"
    players.positions = [169.877] * 1000
    await wait_for(lambda: strip.knob.finished)  # type: ignore[attr-defined]

    for _ in range(5):
        await asyncio.sleep(0.01)
        assert surface.strips[0].ring == (0, RingMode.DOT)
    assert strip.active
    strip.close()


async def test_a_paused_player_keeps_the_strip_active_until_it_is_stopped_or_closed(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(knobs, "PROGRESS_INTERVAL", 0.01)
    players = FakePlayers(SPOTIFY)
    players.progresses["spotify"] = 0.5
    strip = browser(surface, env, players)
    playing = AudioState(streams=(stream(1, "Spotify", "spotify", volume=40),))
    strip.update(playing)
    await wait_for(lambda: strip.knob.status == "Playing")  # type: ignore[attr-defined]

    # a stream that ends while it plays: the application is gone
    strip.update(AudioState())
    assert not strip.active
    strip.update(playing)
    players.playback = "Paused"
    await wait_for(lambda: strip.knob.status == "Paused")  # type: ignore[attr-defined]
    # the browser ends the stream of the paused track: the strip stays, and blinks
    strip.update(AudioState())
    assert strip.active
    assert surface.strips[0].color == Color.WHITE
    await wait_for(lambda: surface.strips[0].ring == (0, RingMode.DOT))
    await wait_for(lambda: surface.strips[0].ring == (6, RingMode.WRAP))
    # the fader sets the volume of the next stream
    strip.on_fader(0.6)
    await settle()
    assert strip.group_volume == 60
    assert backend.calls == []
    # stopped: dark
    players.playback = "Stopped"
    await wait_for(lambda: not strip.active)
    assert surface.strips[0].color == Color.BLACK
    # a stream that starts again gets the volume of the strip
    strip.update(playing)
    await settle()
    assert ("set_stream_volume", 1, 60) in backend.calls

    # closed: the player leaves the bus
    players.playback = "Paused"
    await wait_for(lambda: strip.knob.status == "Paused")  # type: ignore[attr-defined]
    strip.update(AudioState())
    assert strip.active
    players.players = ()
    await wait_for(lambda: not strip.active)
    # a stream that came back while the player was asked keeps the strip active
    strip.update(playing)
    strip.release()
    assert strip.active
    await settle()
    strip.close()


async def test_a_new_strip_finds_the_paused_player_of_its_processes(
    surface: RecordingSurface, env: StripEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(knobs, "PROGRESS_INTERVAL", 0.01)
    # paused before the strip saw a stream (the configuration was loaded again, the daemon started): no process id
    # either, the player's name tells whose it is
    players = FakePlayers(SPOTIFY)
    before = browser(surface, env, players)
    before.update(AudioState(streams=(stream(1, "Spotify", "spotify", volume=40),)))
    before.close()
    players.paused = frozenset({SPOTIFY})
    players.playback = "Paused"
    strip = browser(surface, env, players)
    strip.carry(before)
    strip.update(AudioState())
    assert strip.active
    assert strip.group_volume == 40
    await wait_for(lambda: strip.knob.status == "Paused")  # type: ignore[attr-defined]
    # stopped: nothing keeps it
    players.paused = frozenset()
    players.playback = "Stopped"
    await wait_for(lambda: not strip.active)
    strip.close()
