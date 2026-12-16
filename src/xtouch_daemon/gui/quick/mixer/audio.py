"""
The mixer's own connection to the sound server: a `MixerBackend` (a `PulseBackend` of the mixer) that runs in an event
loop of its own thread, follows the sound server (`changed`), carries out the changes of the strips (`submit`, coalesced
per control, see `gui.domain.mixer_writes.Coalescer`) and meters the strips in view (`watch_levels`, `levels`, see
`gui.domain.mixer_levels.LevelBank`).
"""

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable, Mapping

from PyQt6.QtCore import QObject, pyqtSignal

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.media import MediaPlayers, player_of, process_names
from xtouch_daemon.audio.meter import Capturer, CaptureTarget
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Stream
from xtouch_daemon.config.values import HideStreams, MeterSmoothing
from xtouch_daemon.gui.domain.mixer_levels import DEFAULT_SMOOTHING, LevelBank
from xtouch_daemon.gui.domain.mixer_writes import Coalescer, MixerBackend, Write

log = logging.getLogger(__name__)

STOP_TIMEOUT = 2.0
"""Seconds the window waits for the thread to end when it closes."""
LOST = "Lost the sound server (is pipewire-pulse running?), trying again…"
NOT_YET = "Not connected to the sound server yet"
NO_PLAYERS = "No media players to play or pause"


class MixerAudio(QObject):
    """See the module."""

    changed = pyqtSignal(object, arguments=["state"])
    failed = pyqtSignal(str, arguments=["message"])
    levels = pyqtSignal(object, arguments=["levels"])
    """The levels of the strips metered (`dict[str, int]`, see `LevelBank.take`)."""
    paused = pyqtSignal(object, arguments=["names"])
    """The names of the paused media players and of their processes (`frozenset[str]`)."""

    def __init__(
        self,
        make: Callable[[], MixerBackend],
        capturer: Capturer | None = None,
        players: Callable[[], MediaPlayers] | None = None,
    ) -> None:
        """
        `capturer` captures the meters (by default `pw-record`), `players` makes the media players of the session
        (none: no paused players); tests give fakes.
        """
        super().__init__()
        self._make = make
        self._players = players
        self._capturer = capturer
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._writes: Coalescer | None = None
        self._bank: LevelBank | None = None
        self._watched: dict[str, frozenset[CaptureTarget]] = {}
        self._hide_streams: HideStreams = "filters"
        self._smoothing: tuple[MeterSmoothing, float, float] = DEFAULT_SMOOTHING
        self._backend: MixerBackend | None = None
        self._media: MediaPlayers | None = None
        self._thread: threading.Thread | None = None

    @property
    def started(self) -> bool:
        return self._thread is not None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._main, name="mixer", daemon=True)
        self._thread.start()

    def submit(self, slot: str, write: Write) -> None:
        """Runs `write` in the thread of the connection; while one of `slot` runs, only the latest waits."""
        loop, writes = self._loop, self._writes
        if loop is None or writes is None:
            self._emit(self.failed, NOT_YET)
            return
        with contextlib.suppress(RuntimeError):  # the loop ended meanwhile
            loop.call_soon_threadsafe(writes.submit, slot, write)

    def play_pause(self, streams: tuple[Stream, ...]) -> None:
        """The media player of the streams plays or pauses (MPRIS `PlayPause`), in the thread of the connection."""
        loop, media = self._loop, self._media
        if loop is None or media is None or not streams:
            self._emit(self.failed, NO_PLAYERS)
            return
        with contextlib.suppress(RuntimeError):  # the loop ended meanwhile
            asyncio.run_coroutine_threadsafe(self._play_pause(media, streams), loop)

    async def _play_pause(self, media: MediaPlayers, streams: tuple[Stream, ...]) -> None:
        app = streams[0].app
        if (player := player_of(media.players, streams)) is None:
            self._emit(self.failed, f"{app} has no media player to play or pause")
            return
        try:
            await media.play_pause(player)
        except AudioCommandError as error:
            self._emit(self.failed, f"The media player of {app} did not play or pause: {error}")

    def watch_levels(self, targets: Mapping[str, frozenset[CaptureTarget]]) -> None:
        """Meters these strips from now on (by key), and no others; kept for a connection that comes later."""
        self._watched = dict(targets)
        loop, bank = self._loop, self._bank
        if loop is not None and bank is not None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(bank.watch, self._watched)

    def hide_streams(self, hide: HideStreams) -> None:
        """Leaves out these streams from now on (the daemon's `behavior.hide_streams`); kept for a later connection."""
        self._hide_streams = hide
        if (backend := self._backend) is not None:
            backend.set_hide_streams(hide)

    def smooth_meters(self, smoothing: tuple[MeterSmoothing, float, float]) -> None:
        """The meters keep from flickering as the daemon's do; kept for a later connection."""
        self._smoothing = smoothing
        loop, bank = self._loop, self._bank
        if loop is not None and bank is not None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(bank.smooth, smoothing)

    def stop(self) -> None:
        loop, task, thread = self._loop, self._task, self._thread
        if loop is not None and task is not None:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(task.cancel)
        if thread is not None:
            thread.join(STOP_TIMEOUT)
        self._thread = None

    def _main(self) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            asyncio.run(self._run())

    async def _run(self) -> None:
        backend = self._make()
        backend.set_hide_streams(self._hide_streams)
        self._backend = backend
        self._writes = Coalescer(backend, lambda message: self._emit(self.failed, message))
        self._bank = LevelBank(self._capturer)
        self._bank.smooth(self._smoothing)
        self._bank.watch(self._watched)
        self._task = asyncio.current_task()
        self._loop = asyncio.get_running_loop()
        meters = asyncio.create_task(self._bank.run(lambda levels: self._emit(self.levels, levels)))
        if self._players is not None:
            players = self._media = self._players()
            players.on_change = lambda: self._emit(self.paused, paused_names(players))
            watching = asyncio.create_task(players.run())
        else:
            watching = None
        try:
            await backend.run(self._state)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("The mixer's connection to the sound server failed")
        finally:
            self._loop = None
            self._backend = None
            self._media = None
            if watching is not None:
                watching.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await watching
            meters.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await meters
            await self._bank.close()
            await self._writes.close()

    def _state(self, state: AudioState) -> None:
        if state is DISCONNECTED:
            self._emit(self.failed, LOST)
        if self._bank is not None:
            self._bank.update(state)
        self._emit(self.changed, state)

    @staticmethod
    def _emit(signal: object, value: object) -> None:
        # the window may be gone meanwhile
        with contextlib.suppress(RuntimeError):
            signal.emit(value)  # pyright: ignore[reportAttributeAccessIssue]


def paused_names(players: MediaPlayers) -> frozenset[str]:
    """The names of the paused players and of their processes, as the daemon's slots take them."""
    return frozenset(name for player in players.paused for name in process_names(player))
