"""
Pages and forms build over several frames (`KeptLoader`): the window stays responsive meanwhile, a skeleton shows
only for a build that takes longer than `Theme.placeholderDelay`, and what reaches into a page or a form right after
it was opened (a reveal, a focus) waits until it is made.

The tests hold the build back with an incubation controller of their own: a build goes on only when the test says so
(`Held.finish`), so "still building" is a state to look at and no race against the time.
"""

import pytest
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQml import QQmlComponent
from PyQt6.QtQuick import QQuickItem, QQuickWindow

from tests.gui.quick.conftest import MakeUi
from tests.support.quick import Ui
from xtouch_daemon.gui.domain.tokens import Motion
from xtouch_daemon.gui.quick.building import Incubator
from xtouch_daemon.gui.quick.engine import building_of

HOST = b"""
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
ApplicationWindow {
    width: 400; height: 300; visible: true
    Item {
        id: area
        anchors.fill: parent
        KeptLoader {
            objectName: "kept"
            area: area
            placeholder: Skeleton { rows: 2 }
            sourceComponent: Rectangle { objectName: "content"; width: 100; height: 50 }
        }
    }
}
"""


class Held(Incubator):
    """An incubation controller that builds nothing until `finish` is called: a build is "slow" for as long as the test
    wants."""

    def pump(self) -> None:
        """Lets the events of the window run (a timer, a binding), without building anything."""
        for _ in range(3):
            QGuiApplication.processEvents()

    def finish(self) -> None:
        """Builds all that waits."""
        self.incubateFor(10_000)
        self.pump()


def hold(ui: Ui) -> Held:
    held = Held(building_of(ui.engine), drive=False)
    ui.engine.setIncubationController(held)
    return held


def seen(item: QQuickItem) -> float:
    """How much of `item` shows: its opacity times that of every item above it (the Loader of a `KeptLoader` keeps
    what it builds invisible until it is made)."""
    opacity = 1.0
    above: QQuickItem | None = item
    while above is not None:
        opacity *= above.opacity()
        above = above.parentItem()
    return opacity


def ready(ui: Ui, name: str) -> bool:
    """Whether the `KeptLoader` named `name` has made its content."""
    return bool(ui.item(name).property("ready"))


def host(ui: Ui) -> Ui:
    """A small window with one `KeptLoader` that builds a rectangle, in the engine of `ui`."""
    component = QQmlComponent(ui.engine)
    component.setData(HOST, QUrl("file:///kept_host.qml"))
    window = component.create()
    assert isinstance(window, QQuickWindow), component.errors()
    ui.qtbot.waitExposed(window)
    return Ui(ui.qtbot, ui.app, ui.engine, window)


@pytest.fixture
def slow_after_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The placeholder shows as soon as a build is going on (the delay is 0)."""
    monkeypatch.setattr(Motion, "PLACEHOLDER_DELAY", 0)


@pytest.fixture
def never_slow(monkeypatch: pytest.MonkeyPatch) -> None:
    """A build is never slow enough for the placeholder (the delay is a day)."""
    monkeypatch.setattr(Motion, "PLACEHOLDER_DELAY", 24 * 3600 * 1000)


def focused_row(ui: Ui) -> str:
    """The `objectName` of the row of a form that has the keyboard focus, or an empty string."""
    item: QQuickItem | None = ui.window.activeFocusItem()
    while item is not None:
        if item.objectName().startswith("row_"):
            return item.objectName()
        item = item.parentItem()
    return ""


# -- the placeholder ----------------------------------------------------------------------------------------------


def test_a_slow_build_shows_a_skeleton_until_the_content_is_there(make_ui: MakeUi, slow_after_nothing: None):
    ui = make_ui()
    held = hold(ui)
    hosted = host(ui)
    held.pump()
    assert not ready(hosted, "kept")
    assert hosted.find("content") is None
    assert hosted.shows("skeleton")
    held.finish()
    assert ready(hosted, "kept")
    assert hosted.find("content") is not None
    assert not hosted.shows("skeleton")
    assert seen(hosted.item("content")) == 1


def test_a_fast_build_never_shows_the_skeleton(make_ui: MakeUi, never_slow: None):
    ui = make_ui()
    held = hold(ui)
    hosted = host(ui)
    held.pump()
    assert not ready(hosted, "kept")
    assert not hosted.shows("skeleton")
    assert hosted.find("skeleton") is None
    held.finish()
    assert seen(hosted.item("content")) == 1
    assert hosted.find("skeleton") is None


def test_the_content_fades_in_after_a_skeleton(
    make_ui: MakeUi, slow_after_nothing: None, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(Motion, "enabled", True)
    ui = make_ui()
    held = hold(ui)
    hosted = host(ui)
    held.pump()
    # the skeleton fades in
    hosted.wait_until(lambda: hosted.shows("skeleton"))
    held.finish()
    # the fade has begun, it is not over: both show, the skeleton fading out and the content in
    assert seen(hosted.item("content")) < 1
    hosted.wait_until(lambda: seen(hosted.item("content")) == 1)
    hosted.wait_until(lambda: not hosted.shows("skeleton"))


# -- pages ---------------------------------------------------------------------------------------------------------


def test_a_page_is_still_building_and_then_ready(make_ui: MakeUi, slow_after_nothing: None):
    ui = make_ui()
    held = hold(ui)
    ui.app.showPage("states")
    held.pump()
    assert not ready(ui, "page_states")
    assert ui.find("states_page") is None
    assert ui.shows("skeleton")
    held.finish()
    assert ready(ui, "page_states")
    assert ui.shows("states_page")
    assert not ui.shows("skeleton")


def test_settle_waits_for_a_page_that_builds(ui: Ui):
    ui.app.showPage("states")
    ui.settle()
    assert ui.shows("states_page")


# -- what reaches into a page or a form right after it opened -----------------------------------------------------


def test_a_reveal_waits_for_the_form_of_a_channel(ui: Ui):
    ui.app.showPage("channels")
    # no settle: the page and the form are not made yet
    ui.app.channels.reveal(["channel", "browser", "max_volume"])  # pyright: ignore[reportAttributeAccessIssue]
    ui.settle()
    assert focused_row(ui) == "row_max_volume"


def test_a_reveal_waits_for_a_page_of_the_settings(ui: Ui):
    ui.app.settings.reveal(["behavior", "meters"])  # pyright: ignore[reportAttributeAccessIssue]
    ui.settle()
    assert ui.app.page == "settings"
    assert focused_row(ui) == "row_meters"


def test_a_reveal_that_came_while_the_form_builds_is_done_when_it_is_ready(make_ui: MakeUi, slow_after_nothing: None):
    ui = make_ui()
    held = hold(ui)
    ui.app.showPage("channels")
    ui.app.channels.reveal(["channel", "browser", "max_volume"])  # pyright: ignore[reportAttributeAccessIssue]
    held.pump()
    assert focused_row(ui) == ""
    held.finish()
    # the page, then its form, are built one after the other
    held.finish()
    held.finish()
    assert focused_row(ui) == "row_max_volume"


def test_the_condition_of_a_state_takes_the_focus_when_its_page_is_made(ui: Ui):
    ui.app.showPage("states")
    ui.app.states.reveal(["state", "call", "when"])  # pyright: ignore[reportAttributeAccessIssue]
    ui.settle()
    item: QQuickItem | None = ui.window.activeFocusItem()
    while item is not None and item.objectName() != "when_field":
        item = item.parentItem()
    assert item is not None, "the field of the condition has no focus"


def test_a_page_shows_only_once_its_parts_are_made_too(slow_after_nothing: None, ui: Ui):
    # the Loader of a page is Ready once its own item is made; the lists and forms in it are built for many frames
    # after that, and the page would show half of itself and grow
    held = hold(ui)
    ui.app.showPage("channels")
    holder = ui.item("page_channels")
    while holder.property("item") is None:
        held.incubateFor(4)
        held.pump()
    assert held.incubatingObjectCount() > 0
    page = holder.property("item")
    assert not ready(ui, "page_channels")
    assert seen(page) == 0
    veil = next(child for child in holder.childItems() if child.objectName() == "placeholder")
    assert veil.isVisible()

    held.finish()
    assert ready(ui, "page_channels")
    assert seen(page) == 1


# -- quiet while a page builds and appears ------------------------------------------------------------------------


def test_sizes_take_no_time_while_a_page_builds_and_in_the_frames_it_first_shows(make_ui: MakeUi):
    ui = make_ui()
    held = hold(ui)
    hosted = host(ui)
    held.pump()
    kept = hosted.item("kept")
    # building: quiet
    assert kept.property("settling") is True
    held.finish()
    assert ready(hosted, "kept")
    # made: quiet until the window has drawn it, then quiet no longer
    assert kept.property("settling") is True
    hosted.wait_until(lambda: kept.property("settling") is False)
    assert kept.property("settleFrames") == 0


SKELETON = b"""
import QtQuick
import XTouch.Controls
Item { width: 400; height: 300; Skeleton { objectName: "skeleton"; rows: 3 } }
"""


def skeleton(ui: Ui) -> QQuickItem:
    component = QQmlComponent(ui.engine)
    component.setData(SKELETON, QUrl("file:///skeleton.qml"))
    root = component.create()
    assert root is not None, component.errors()
    ui.keep = root  # pyright: ignore[reportAttributeAccessIssue]
    item = root.findChild(QQuickItem, "skeleton")
    assert item is not None
    return item


def test_a_wave_runs_down_the_rows_of_a_skeleton(make_ui: MakeUi, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(Motion, "enabled", True)
    ui = make_ui()
    item = skeleton(ui)
    assert item.property("waving") is True
    ui.wait_until(lambda: item.property("phase") > 0)
    # each row is a little later in the wave than the one above
    item.setProperty("phase", 0.25)
    levels = [item.level(at) for at in range(3)]  # pyright: ignore[reportAttributeAccessIssue]
    assert len(set(levels)) == 3
    assert all(0 <= level <= 1 for level in levels)


def test_without_motion_a_skeleton_stands_still(ui: Ui):
    item = skeleton(ui)
    assert item.property("waving") is False
    assert item.level(1) == 0  # pyright: ignore[reportAttributeAccessIssue]
