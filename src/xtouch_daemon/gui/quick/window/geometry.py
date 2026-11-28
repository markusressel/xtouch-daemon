"""
The size and place of the window: what it remembers between runs (the size, in the settings) and what a new window
takes over from the old one for a new zoom (the geometry before it was maximized).
"""

from PyQt6.QtCore import QRect, QSettings
from PyQt6.QtQuick import QQuickWindow

MINIMUM_WINDOW = (640, 480)
"""The smallest size the window remembers."""


class WindowGeometry:
    """Knows the normal (not maximized) geometry of a window, and keeps its size in the settings."""

    def __init__(self) -> None:
        self.normal: QRect | None = None
        """The geometry while the window was last windowed: where a maximized window goes back to."""

    def remember(self, window: QQuickWindow | None) -> None:
        """The window moved or resized: keeps its geometry while it is windowed."""
        if window is not None and window.visibility() == QQuickWindow.Visibility.Windowed:
            self.normal = window.geometry()

    def current(self, window: QQuickWindow) -> tuple[QRect, bool]:
        """The geometry a new window takes over, and whether the window is maximized."""
        maximized = window.visibility() == QQuickWindow.Visibility.Maximized
        return (self.normal if maximized and self.normal is not None else window.geometry()), maximized

    def restore_size(self, window: QQuickWindow) -> None:
        """Gives `window` the size of the last run, as far as the screen has room for it."""
        size = QSettings().value("window/size")
        try:
            width, height = (int(part) for part in str(size).split("x"))
        except ValueError:
            return
        screen = window.screen()
        room = screen.availableGeometry() if screen is not None else None
        if room is not None:
            width, height = min(width, room.width()), min(height, room.height())
        window.resize(max(width, MINIMUM_WINDOW[0]), max(height, MINIMUM_WINDOW[1]))

    def save_size(self, window: QQuickWindow | None) -> None:
        """Keeps the size of `window` for the next run, while it is windowed."""
        if window is not None and window.visibility() == QQuickWindow.Visibility.Windowed:
            QSettings().setValue("window/size", f"{window.width()}x{window.height()}")
