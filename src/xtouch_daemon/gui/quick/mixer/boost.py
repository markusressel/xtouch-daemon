"""
The boosts the mixer writes into the configuration file (`[boost]`, see `gui.domain.boost_file`): a change waits until
the control rests for `WRITE_DELAY_MS`, so clicks in a row make one write, never one per step. The daemon loads the
file again by itself.
"""

from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.audio.model import Direction
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.gui.domain import boost_file

WRITE_DELAY_MS = 500
"""How long the control of a boost rests before the file is written."""

type Write = Callable[[Path, list[tuple[Direction, str, str, tuple[tuple[str, str], ...], float]]], None]


class BoostWriter(QObject):
    """See the module. `path` tells the file: the daemon's, else the default one."""

    failed = pyqtSignal(str, arguments=["message"])

    def __init__(
        self,
        path: Callable[[], Path],
        parent: QObject | None = None,
        delay_ms: int = WRITE_DELAY_MS,
        write: Write = boost_file.write,
    ) -> None:
        super().__init__(parent)  # pyright: ignore[reportArgumentType]  (PyQt6 types the parent as Self)
        self._path = path
        self._write = write
        self._pending: dict[tuple[Direction, str], tuple[str, tuple[tuple[str, str], ...], float]] = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(delay_ms)
        self._timer.timeout.connect(self.flush)

    def set(
        self, direction: Direction, name: str, description: str, others: tuple[tuple[str, str], ...], decibels: float
    ) -> None:
        """The boost of a device, written once the control rests (each change starts the wait again)."""
        self._pending[(direction, name)] = (description, others, decibels)
        self._timer.start()

    @property
    def waiting(self) -> bool:
        """Whether a change waits to be written."""
        return bool(self._pending)

    def flush(self) -> None:
        """Writes what waits, at once (also when the window closes)."""
        self._timer.stop()
        if not self._pending:
            return
        changes = [(direction, name, *rest) for (direction, name), rest in self._pending.items()]
        self._pending.clear()
        path = self._path()
        try:
            self._write(path, changes)
        except (ConfigError, OSError) as e:
            self.failed.emit(f"The boost is not saved: {e}")
