"""
The mixer's own connection to the sound server: a `MixerBackend` (a `PulseBackend` of the GUI) that runs in an event
loop of its own thread, follows the sound server (`changed`) and carries out the changes of the page Mixer
(`submit`), coalesced per control (see `gui.domain.mixer.Coalescer`). Started when the page is first shown.
"""

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from xtouch_daemon.audio.model import DISCONNECTED, AudioState
from xtouch_daemon.gui.domain.mixer import Coalescer, MixerBackend, Write

log = logging.getLogger(__name__)

STOP_TIMEOUT = 2.0
"""Seconds the window waits for the thread to end when it closes."""


class MixerAudio(QObject):
    """See the module."""

    changed = pyqtSignal(object, arguments=["state"])
    failed = pyqtSignal(str, arguments=["message"])

    def __init__(self, make: Callable[[], MixerBackend]) -> None:
        super().__init__()
        self._make = make
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task[None] | None = None
        self._writes: Coalescer | None = None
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
            self._emit(self.failed, "not connected to the sound server yet")
            return
        with contextlib.suppress(RuntimeError):  # the loop ended meanwhile
            loop.call_soon_threadsafe(writes.submit, slot, write)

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
        self._writes = Coalescer(backend, lambda message: self._emit(self.failed, message))
        self._task = asyncio.current_task()
        self._loop = asyncio.get_running_loop()
        try:
            await backend.run(self._state)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("The mixer's connection to the sound server failed")
        finally:
            await self._writes.close()
            self._loop = None

    def _state(self, state: AudioState) -> None:
        if state is DISCONNECTED:
            self._emit(self.failed, "lost the sound server (is pipewire-pulse running?), trying again")
        self._emit(self.changed, state)

    @staticmethod
    def _emit(signal: object, value: object) -> None:
        # the window may be gone meanwhile
        with contextlib.suppress(RuntimeError):
            signal.emit(value)  # pyright: ignore[reportAttributeAccessIssue]
