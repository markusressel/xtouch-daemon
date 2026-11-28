"""
Driving the window in Qt Quick from a test: find an item by its `objectName`, click it, type into it, press keys.
QML items have no widgets to look at; a test names what it needs in the QML (`objectName: "rail_slots"`).
"""

import contextlib
from collections.abc import Callable, Iterator
from typing import Any

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, Qt
from PyQt6.QtGui import QGuiApplication, QImage, QKeyEvent
from PyQt6.QtQml import QQmlApplicationEngine
from PyQt6.QtQuick import QQuickItem, QQuickWindow
from PyQt6.QtTest import QTest
from pytestqt.exceptions import TimeoutError as WaitTimeout
from pytestqt.qtbot import QtBot

from xtouch_daemon.gui.quick.app import App

INCUBATION_TIMEOUT = 20_000
"""How long `Ui.settle` waits for the pages and forms that are still being built, in ms of real time."""

MOUSE: Any = QTest
"""QTest, for the clicks on a QWindow: the stubs of PyQt6 type its functions for widgets only."""


class Ui:
    """The window of a test: its `app` (the backends), the QML `window`, and ways to drive it."""

    def __init__(self, qtbot: QtBot, app: App, engine: QQmlApplicationEngine, window: QQuickWindow) -> None:
        self.qtbot = qtbot
        self.app = app
        self.engine = engine
        self.window = window

    # -- finding --------------------------------------------------------------------------------------------------

    def all_items(self) -> Iterator[QQuickItem]:
        """Every item of the window, through the tree of items (delegates of a Repeater are no QObject children),
        also those of popups (they live in the overlay of the window)."""
        root = self.window.contentItem()
        assert root is not None
        stack = [root.parentItem() or root]
        while stack:
            item = stack.pop()
            yield item
            stack.extend(reversed(item.childItems()))

    def find(self, name: str) -> QQuickItem | None:
        """The first item named `name`, or None."""
        return next((item for item in self.all_items() if item.objectName() == name), None)

    def item(self, name: str) -> QQuickItem:
        """
        The item named `name`; fails the test without one. A list makes the row of an item that is out of its view only
        when the list has its final height, which a zero-length animation gives at the next tick of the animation
        driver (not before): the lookup waits for it, drawing the window, instead of failing at once.
        """
        found = self.find(name)
        if found is None:
            self.qtbot.waitUntil(lambda: self.grab() is not None and self.find(name) is not None, timeout=2000)
            found = self.find(name)
        assert found is not None, f"no item named {name!r}"
        return found

    def items(self, name: str) -> list[QQuickItem]:
        """Every item named `name`, e.g. the delegates of a list."""
        return [item for item in self.all_items() if item.objectName() == name and item.isVisible()]

    def shows(self, name: str) -> bool:
        """Whether the item named `name` is there and visible (and all items above it are)."""
        found = self.find(name)
        return found is not None and found.isVisible() and found.opacity() > 0

    @staticmethod
    def value(item: QObject, name: str) -> Any:
        return item.property(name)

    def text(self, name: str) -> str:
        return str(self.item(name).property("text"))

    # -- doing ----------------------------------------------------------------------------------------------------

    def center(self, item: QQuickItem) -> QPoint:
        point = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
        return point.toPoint()

    def click(
        self, target: str | QQuickItem, button: Qt.MouseButton = Qt.MouseButton.LeftButton, at: QPointF | None = None
    ) -> None:
        """Clicks the middle of an item (or `at`, in its coordinates) with the mouse, as a user does."""
        # the window lays out what changed when it draws: before that, an item may not be where the click goes, and a
        # list may not have made the row yet (a ListView makes its rows when it lays out)
        self.grab()
        item = self.item(target) if isinstance(target, str) else target
        assert item.isVisible(), f"{item.objectName()!r} does not show"
        self.wait_reachable(item)
        point = self.center(item) if at is None else item.mapToScene(at).toPoint()
        MOUSE.mouseClick(self.window, button, Qt.KeyboardModifier.NoModifier, point)
        self.settle()

    @staticmethod
    def reachable(item: QQuickItem) -> bool:
        """Whether the middle of `item` is inside every clipping item above it: a click there reaches it."""
        middle = QPointF(item.width() / 2, item.height() / 2)
        above = item.parentItem()
        while above is not None:
            if above.clip():
                at = item.mapToItem(above, middle)
                if not (0 <= at.x() <= above.width() and 0 <= at.y() <= above.height()):
                    return False
            above = above.parentItem()
        return True

    def wait_reachable(self, item: QQuickItem) -> None:
        """
        Scrolls `item` into view until a click reaches it. A page lays out in steps (a zero-length animation ends at
        the next tick of the animation driver, not at once), so a list may still grow, and an item scrolled into view
        before that is out of it again. Waits for the layout (the item stays where it is) instead of clicking beside
        the item; an item that stays out of reach (a test that clicks beside it on purpose) is clicked after the wait.
        """

        last: list[QPointF] = []

        def check() -> bool:
            self.bring_into_view(item)
            here = item.mapToScene(QPointF(0, 0))
            # reachable, and not moving: two checks in a row put it in the same place
            still = bool(last) and last[-1] == here
            last.append(here)
            return still and self.reachable(item)

        with contextlib.suppress(WaitTimeout):
            self.qtbot.waitUntil(check, timeout=2000)

    def bring_into_view(self, item: QQuickItem) -> None:
        """Scrolls every list or page that holds `item` (a Flickable) so it shows, as a user would before a click."""
        parent = item.parentItem()
        while parent is not None:
            if parent.inherits("QQuickFlickable"):
                top = item.mapToItem(parent, QPointF(0, 0)).y()
                bottom = top + item.height()
                y = float(parent.property("contentY"))
                if top < 0:
                    parent.setProperty("contentY", y + top)
                elif bottom > parent.height():
                    parent.setProperty("contentY", y + min(top, bottom - parent.height()))
                self.settle()
            parent = parent.parentItem()

    def double_click(self, target: str | QQuickItem) -> None:
        item = self.item(target) if isinstance(target, str) else target
        MOUSE.mouseDClick(self.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, self.center(item))
        self.settle()

    def key(self, key: Qt.Key, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
        """Presses a key in the window, at the item with the focus."""
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            QGuiApplication.sendEvent(self.window, QKeyEvent(kind, key, modifiers))
        self.settle()

    def type(self, text: str) -> None:
        """Types `text` into the item with the focus."""
        for char in text:
            for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                QGuiApplication.sendEvent(self.window, QKeyEvent(kind, 0, Qt.KeyboardModifier.NoModifier, char))
        self.settle()

    def focus(self, target: str | QQuickItem) -> None:
        item = self.item(target) if isinstance(target, str) else target
        item.forceActiveFocus()
        self.settle()

    def settle(self) -> None:
        """
        Lets QML do what is pending: bindings, layouts, zero-length animations, and the pages and forms that are
        still being built (they build over several frames, see `KeptLoader`): it returns when all of them are made.
        """
        for _ in range(3):
            QGuiApplication.processEvents()
        controller = self.engine.incubationController()
        if controller is not None and controller.incubatingObjectCount():
            self.qtbot.waitUntil(lambda: controller.incubatingObjectCount() == 0, timeout=INCUBATION_TIMEOUT)
            for _ in range(3):
                QGuiApplication.processEvents()

    def wait_until(self, check: Callable[[], bool], timeout: int = 2000) -> None:
        self.qtbot.waitUntil(check, timeout=timeout)

    def grab(self) -> QImage:
        """The window as it shows now."""
        self.settle()
        return self.window.grabWindow()
