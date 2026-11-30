"""
Where the panels of the window are: the Device above the configuration at first, the Log under it (hidden at first).
Each can go to any side of the configuration, or into a window of its own (a `Window` of QML, not a popup), and
the window remembers it. The configuration is what the window edits: it stays and takes the room that is left.

A panel moves by the View menu, by the menu of its header, or by a drag of its header: dropped near a side of the
window it goes there (`drop_place`), dropped outside the window it goes into a window of its own.
"""

from PyQt6.QtCore import QObject, QSettings, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

PLACES = ("top", "bottom", "left", "right", "window")
"""Where a panel can be: at a side of the configuration, or in a window of its own."""
PLACE_TITLES = {
    "top": "Above",
    "bottom": "Under",
    "left": "At the left",
    "right": "At the right",
    "window": "In a window",
}
"""How the View menu names the places."""
PLACE_ICONS = {
    "top": "dock-top",
    "bottom": "dock-bottom",
    "left": "dock-left",
    "right": "dock-right",
    "window": "dock-window",
}
"""The icons of the places in the menu of a panel's header."""
SIDES = ("top", "bottom", "left", "right")
DROP_EDGE = 0.25
"""
How near a side of the window a dragged panel is dropped to go there, as a share of the width (left, right) or the
height (top, bottom). Dropped farther in, it stays where it was.
"""
DEVICE_SIZE = 380
"""The height of the Device above the configuration until it is made larger or smaller."""
LOG_SIZE = 220
SIZES = {"device": DEVICE_SIZE, "log": LOG_SIZE}
MINIMUM = 40
"""The smallest extent a panel is kept at: its bar and a line."""
MINIMUM_HEIGHT = 120
"""The least height of a panel above or under the configuration until it says otherwise (`minimumSize`)."""


class Panel(QObject):
    """One panel: whether it shows, at which side (or in a window of its own), and how large."""

    changed = pyqtSignal(arguments=[])
    minimumSizeChanged = pyqtSignal(arguments=[])

    def __init__(self, name: str, title: str, place: str, shown: bool, parent: QObject | None = None) -> None:
        super().__init__(parent)  # pyright: ignore[reportArgumentType]  (PyQt6 types the parent as Self)
        self._name = name
        self._title = title
        self._minimum = float(MINIMUM_HEIGHT)
        settings = QSettings()
        stored = settings.value(self._key("place"), place)
        self._place = stored if stored in PLACES else place
        self._shown = settings.value(self._key("shown"), shown, type=bool) is True
        side = settings.value(self._key("side"), self._place if self._place in SIDES else place)
        self._side = side if side in SIDES else "top"
        """The side it was at last: where it goes back to from a window of its own."""
        size = settings.value(self._key("size"), SIZES[name])
        try:
            self._size = max(MINIMUM, int(size))  # pyright: ignore[reportArgumentType]
        except TypeError, ValueError:
            self._size = SIZES[name]

    def _key(self, field: str) -> str:
        return f"panels/{self._name}/{field}"

    @pyqtProperty(str, constant=True)
    def name(self) -> str:  # pyright: ignore[reportRedeclaration]
        """`device` or `log`."""
        return self._name

    @pyqtProperty(str, constant=True)
    def title(self) -> str:  # pyright: ignore[reportRedeclaration]
        return self._title

    @pyqtProperty(str, notify=changed)
    def place(self) -> str:  # pyright: ignore[reportRedeclaration]
        """`top`, `bottom`, `left`, `right` or `window`."""
        return self._place

    @pyqtProperty(str, notify=changed)
    def side(self) -> str:  # pyright: ignore[reportRedeclaration]
        """The side it was at last (`top`, `bottom`, `left` or `right`): Dock goes back there from a window."""
        return self._side

    @pyqtProperty("QVariantList", notify=changed)
    def menu(self) -> list[dict[str, str | bool]]:  # pyright: ignore[reportRedeclaration]
        """The places in the menu of its header: `id`, `text`, `icon`, `checked` for the place it is at."""
        return [
            {"id": place, "text": PLACE_TITLES[place], "icon": PLACE_ICONS[place], "checked": place == self._place}
            for place in PLACES
        ]

    @pyqtProperty(bool, notify=changed)
    def shown(self) -> bool:  # pyright: ignore[reportRedeclaration]
        return self._shown

    @pyqtProperty(int, notify=changed)
    def size(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Its height at the top or bottom, its width at a side (in a window: its height); kept at the end of a drag."""
        return self._size

    @pyqtProperty(float, notify=minimumSizeChanged)
    def minimumSize(self) -> float:  # pyright: ignore[reportRedeclaration]
        """The least height of the panel above or under the configuration: the panel sets it from its content."""
        return self._minimum

    @minimumSize.setter
    def minimumSize(self, value: float) -> None:
        if value != self._minimum:
            self._minimum = value
            self.minimumSizeChanged.emit()

    @pyqtSlot(str)
    def setPlace(self, place: str) -> None:
        if place in PLACES and place != self._place:
            self._place = place
            settings = QSettings()
            settings.setValue(self._key("place"), place)
            if place in SIDES:
                self._side = place
                settings.setValue(self._key("side"), place)
            self.changed.emit()

    @pyqtSlot()
    def dock(self) -> None:
        """Back from a window of its own to the side it was at last."""
        self.setPlace(self._side)

    @pyqtSlot(bool)
    def setShown(self, shown: bool) -> None:
        if shown != self._shown:
            self._shown = shown
            QSettings().setValue(self._key("shown"), shown)
            self.changed.emit()

    @pyqtSlot()
    def toggle(self) -> None:
        self.setShown(not self._shown)

    @pyqtSlot(int)
    def setSize(self, size: int) -> None:
        """Keeps the extent the user dragged it to (not while it is dragged: settings cost time)."""
        size = max(MINIMUM, size)
        if size != self._size:
            self._size = size
            QSettings().setValue(self._key("size"), size)
            self.changed.emit()


class Panels(QObject):
    """The panels the user can move: `device` and `log`."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)  # pyright: ignore[reportArgumentType]  (PyQt6 types the parent as Self)
        self.device_panel = Panel("device", "Device", "top", True, self)
        self.log_panel = Panel("log", "Log", "bottom", False, self)

    @pyqtProperty(QObject, constant=True)
    def device(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self.device_panel

    @pyqtProperty(QObject, constant=True)
    def log(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self.log_panel

    @pyqtSlot(float, float, float, float, result=str)  # pyright: ignore[reportArgumentType]
    def dropPlace(self, x: float, y: float, width: float, height: float) -> str:
        """Where a panel dragged by its header goes when it is dropped at `x`, `y` of the window (see `drop_place`)."""
        return drop_place(x, y, width, height)

    @pyqtProperty("QVariantList", constant=True)
    def places(self) -> list[dict[str, str]]:  # pyright: ignore[reportRedeclaration]
        return [{"id": place, "text": PLACE_TITLES[place]} for place in PLACES]


def drop_place(x: float, y: float, width: float, height: float) -> str:
    """
    Where a panel goes that is dropped at `x`, `y` of a window of `width` × `height`: the side it is nearest to, if it
    is within `DROP_EDGE` of it; `window` outside the window (a window of its own); `""` farther in (it stays).
    """
    if width <= 0 or height <= 0 or not (0 <= x <= width and 0 <= y <= height):
        return "window"
    shares = {"left": x / width, "right": 1 - x / width, "top": y / height, "bottom": 1 - y / height}
    side = min(shares, key=lambda side: shares[side])
    return side if shares[side] <= DROP_EDGE else ""
