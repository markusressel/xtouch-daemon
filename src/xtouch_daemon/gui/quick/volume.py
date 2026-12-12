"""The questions of a volume bar to `gui/domain/volume.py`, for QML: `XTouch.Controls/VolumeBar.qml` takes it as
`scale`.
"""

from collections.abc import Callable

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.gui.domain import volume
from xtouch_daemon.gui.domain.mixer import MAX_VOLUME, volume_text

STEPS = {"fine": volume.FINE_STEP, "page": volume.PAGE_STEP}
"""The step of each `size` of `stepped`; any other size steps by `volume.STEP`."""


class BarScale(QObject):
    """
    The range of a volume bar, in percent, where it snaps, how it steps, and how it writes a value. Home and End go
    to `home` and `end`.
    """

    def __init__(
        self, range: volume.Range, text: Callable[[float], str], home: int, end: int, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)  # pyright: ignore[reportArgumentType]  (PyQt6 types the parent as Self)
        self._range = range
        self._text = text
        self._home = home
        self._end = end

    @pyqtProperty(int, constant=True)
    def minimum(self) -> int:  # pyright: ignore[reportRedeclaration]
        return self._range.minimum

    @pyqtProperty(int, constant=True)
    def maximum(self) -> int:  # pyright: ignore[reportRedeclaration]
        return self._range.maximum

    @pyqtProperty(int, constant=True)
    def shownMinimum(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Where the whole bar starts: the range's `minimum`, or lower in a group of bars."""
        return self._range.shown[0]

    @pyqtProperty(int, constant=True)
    def shownMaximum(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Where the whole bar ends: the range's `maximum`, or higher in a group of bars."""
        return self._range.shown[1]

    @pyqtProperty(int, constant=True)
    def unity(self) -> int:  # pyright: ignore[reportRedeclaration]
        """The notch; the fill starts at it, or at the start of the bar where that is lower."""
        return self._range.unity

    @pyqtProperty("QVariantList", constant=True)
    def ticks(self) -> list[int]:  # pyright: ignore[reportRedeclaration]
        """The values of the ticks under the bar; the one of `unity` is taller."""
        return self._range.ticks()

    @pyqtProperty(int, constant=True)
    def home(self) -> int:  # pyright: ignore[reportRedeclaration]
        return self._home

    @pyqtProperty(int, constant=True)
    def end(self) -> int:  # pyright: ignore[reportRedeclaration]
        return self._end

    @pyqtSlot(float, float, float, bool, result=int)  # pyright: ignore[reportArgumentType]
    def dragged(self, start: float, moved: float, width: float, fine: bool) -> int:
        return self._range.dragged(start, moved, width, fine)

    @pyqtSlot(float, int, str, result=int)  # pyright: ignore[reportArgumentType]
    def stepped(self, value: float, steps: int, size: str) -> int:
        """`size`: `step` (the wheel, an arrow key), `fine` (with Shift) or `page` (Page Up, Page Down)."""
        return self._range.stepped(value, steps, STEPS.get(size, volume.STEP))

    @pyqtSlot(float, result=str)  # pyright: ignore[reportArgumentType]
    def text(self, value: float) -> str:
        return self._text(value)


def volume_scale(
    parent: QObject | None = None, maximum: int = MAX_VOLUME, minimum: int = 0, end: int | None = None
) -> BarScale:
    """
    A volume: `minimum` to `maximum` %, the notch at 100 %, the bar shown from 0 to `end` (a group's end, by default
    `maximum`). Home goes to `minimum`, End to 100 % (not to the loudest), within the range.
    """
    range = volume.Range(minimum, maximum, 100, 0, end)
    return BarScale(range, volume_text, minimum, min(100, maximum), parent)


def balance_scale(parent: QObject | None = None) -> BarScale:
    """A balance: all the way left (-100) to all the way right (100), the notch in the middle."""
    return BarScale(volume.Range(-100, 100, 0), volume.balance_text, -100, 100, parent)
