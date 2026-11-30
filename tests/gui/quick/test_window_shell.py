"""The window in Qt Quick around the pages: panels, theme, status line, preview, problems, popovers, the trial."""

from pathlib import Path
from typing import Any

import pytest
from PyQt6.QtCore import QObject, QPoint, QPointF, QProcess, QSettings, Qt
from PyQt6.QtTest import QTest

from tests.gui.quick.conftest import MakeUi
from tests.support.dialogs import FakeDialogs
from tests.support.quick import Ui
from xtouch_daemon.gui.domain.live_preview import Place
from xtouch_daemon.gui.domain.tokens import THEMES, ThemeMode
from xtouch_daemon.gui.quick import errors
from xtouch_daemon.gui.quick.details import Entry
from xtouch_daemon.gui.quick.theme import load_mode
from xtouch_daemon.gui.quick.window import messages
from xtouch_daemon.gui.quick.window.hover import first_paragraph
from xtouch_daemon.gui.quick.window.panels import Panels, drop_place

MOUSE: Any = QTest


def children(ui: Ui, name: str) -> QObject:
    for item in ui.all_items():
        for child in item.children():
            if child.objectName() == name:
                return child
    raise AssertionError(f"no object named {name!r}")


def is_open(ui: Ui, name: str) -> bool:
    return children(ui, name).property("opened") is True


def edit(ui: Ui) -> None:
    ui.app.editor.document.set(("behavior", "max_volume"), 110)
    ui.app.editor.edited()
    ui.settle()


# -- the layout ---------------------------------------------------------------------------------------------------


def test_the_device_is_above_the_configuration_at_first_and_the_log_is_hidden(ui: Ui):
    panels = ui.app.shell.panels
    assert (panels.device.place, panels.device.shown) == ("top", True)  # pyright: ignore[reportAttributeAccessIssue]
    assert (panels.log.place, panels.log.shown) == ("bottom", False)  # pyright: ignore[reportAttributeAccessIssue]
    assert ui.shows("devicePanel")
    assert not ui.shows("logPanel")
    device = ui.item("devicePanel")
    page = ui.item("page_slots")
    assert device.mapToScene(QPointF(0, 0)).y() < page.mapToScene(QPointF(0, 0)).y()


def test_a_panel_goes_to_another_side_and_the_window_remembers_it(make_ui: MakeUi, ui: Ui):
    ui.app.shell.trigger("device.place.left")
    ui.app.shell.trigger("log")
    ui.app.shell.trigger("log.place.right")
    ui.grab()
    ui.grab()

    device = ui.item("devicePanel")
    page = ui.item("page_slots")
    assert device.mapToScene(QPointF(0, 0)).x() < page.mapToScene(QPointF(0, 0)).x()
    log = ui.item("logPanel")
    assert log.mapToScene(QPointF(0, 0)).x() > page.mapToScene(QPointF(0, 0)).x()
    assert QSettings().value("panels/device/place") == "left"
    assert QSettings().value("panels/log/place") == "right"

    # the next window
    after = make_ui()
    panels = after.app.shell.panels
    assert panels.device.place == "left"  # pyright: ignore[reportAttributeAccessIssue]
    assert panels.log.place == "right"  # pyright: ignore[reportAttributeAccessIssue]
    assert panels.log.shown  # pyright: ignore[reportAttributeAccessIssue]


def test_a_panel_in_a_window_of_its_own_and_back(ui: Ui):
    ui.app.shell.trigger("device.place.window")
    ui.settle()

    window = children(ui, "deviceWindow")
    assert window.property("visible") is True
    ui.app.shell.trigger("device.place.top")
    ui.settle()
    assert window.property("visible") is False
    assert ui.shows("devicePanel")


@pytest.mark.parametrize(
    ("x", "y", "place"),
    [
        (500, 10, "top"),
        (500, 790, "bottom"),
        (10, 400, "left"),
        (990, 400, "right"),
        (500, 400, ""),  # in the middle: it stays
        (-5, 400, "window"),
        (500, 801, "window"),
    ],
)
def test_a_panel_dropped_near_a_side_goes_there_and_outside_into_a_window(x: float, y: float, place: str):
    assert drop_place(x, y, 1000, 800) == place


def test_a_panel_in_a_window_goes_back_to_the_side_it_was_at_last():
    panels = Panels()
    panel = panels.device_panel
    panel.setPlace("right")
    panel.setPlace("window")
    assert panel.side == "right"
    assert [entry["id"] for entry in panel.menu if entry["checked"]] == ["window"]
    panel.dock()
    assert panel.place == "right"
    # and the next window knows it too
    again = Panels()
    after = again.device_panel
    after.setPlace("window")
    after.dock()
    assert after.place == "right"


def drag_header(ui: Ui, name: str, end: QPoint, steps: int = 10) -> None:
    """Drags the header of the panel `name` from its grip to `end` (a point of the window) and lets it go."""
    start = ui.center(ui.item(f"panelGrip_{name}"))
    MOUSE.mousePress(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    for step in range(1, steps + 1):
        MOUSE.mouseMove(ui.window, start + (end - start) * step / steps)
        ui.settle()
    MOUSE.mouseRelease(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
    ui.settle()


def test_a_drag_of_the_header_makes_room_where_the_panel_goes_and_puts_it_there(ui: Ui):
    panels = ui.app.shell.panels
    area = ui.item("panes")
    right = area.mapToScene(QPointF(area.width() - 5, area.height() / 2)).toPoint()
    start = ui.center(ui.item("panelGrip_device"))
    MOUSE.mousePress(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    for step in range(1, 11):
        MOUSE.mouseMove(ui.window, start + (right - start) * step / 10)
        ui.settle()
    ui.grab()
    # a picture of the panel under the mouse, a placeholder at the right, and the top gave its room back
    ghost = ui.item("panelGhost")
    assert ghost.isVisible()
    assert ghost.mapToScene(QPointF(0, 0)).x() < right.x() < ghost.mapToScene(QPointF(ghost.width(), 0)).x()
    placeholder = ui.item("panelPlaceholder_device_right")
    assert placeholder.isVisible()
    assert placeholder.mapToScene(QPointF(0, 0)).x() > area.mapToScene(QPointF(area.width() / 2, 0)).x()
    assert ui.item("page_slots").mapToScene(QPointF(0, 0)).y() < ui.item("panelGrip_device").height() + 60
    assert panels.device.place == "top"  # pyright: ignore[reportAttributeAccessIssue]
    MOUSE.mouseRelease(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, right)
    ui.settle()
    assert panels.device.place == "right"  # pyright: ignore[reportAttributeAccessIssue]
    assert not ui.item("panelGhost").isVisible()
    ui.grab()
    ui.grab()
    page = ui.item("page_slots")
    assert ui.item("devicePanel").mapToScene(QPointF(0, 0)).x() > page.mapToScene(QPointF(0, 0)).x()
    assert not placeholder.isVisible()


def test_a_header_dropped_in_the_middle_leaves_the_panel_where_it_is(ui: Ui):
    area = ui.item("panes")
    drag_header(ui, "device", area.mapToScene(QPointF(area.width() / 2, area.height() / 2)).toPoint())
    assert ui.app.shell.panels.device.place == "top"  # pyright: ignore[reportAttributeAccessIssue]


def test_a_header_dropped_outside_the_window_opens_the_panel_in_a_window_of_its_own(ui: Ui):
    drag_header(ui, "device", QPoint(ui.window.width() + 40, 200))
    assert ui.app.shell.panels.device.place == "window"  # pyright: ignore[reportAttributeAccessIssue]
    assert children(ui, "deviceWindow").property("visible") is True


def test_the_buttons_of_the_header_float_dock_move_and_hide_the_panel(ui: Ui):
    panels = ui.app.shell.panels
    ui.click("panelFloat_device")
    ui.settle()
    assert panels.device.place == "window"  # pyright: ignore[reportAttributeAccessIssue]
    # in its window the same button docks it back: the item is there, the test presses it directly
    panels.device.dock()  # pyright: ignore[reportAttributeAccessIssue]
    ui.settle()
    assert panels.device.place == "top"  # pyright: ignore[reportAttributeAccessIssue]
    ui.click("panelPlace_device")
    ui.settle()
    ui.click("panelPlaces_device_left")
    ui.settle()
    assert panels.device.place == "left"  # pyright: ignore[reportAttributeAccessIssue]
    ui.click("panelHide_device")
    ui.settle()
    assert not panels.device.shown  # pyright: ignore[reportAttributeAccessIssue]
    assert not ui.app.shell.checkedMap.get("device", False)


def test_the_panels_keep_their_size_and_ignore_what_is_not_a_place():
    panels = Panels()
    panels.device_panel.setSize(500)
    panels.device_panel.setSize(3)
    panels.device_panel.setPlace("nowhere")
    assert (panels.device_panel.size, panels.device_panel.place) == (40, "top")
    QSettings().setValue("panels/log/place", "sideways")
    QSettings().setValue("panels/log/size", "wide")
    assert Panels().log_panel.place == "bottom"
    assert Panels().log_panel.size == 220


# -- theme, rail, status ------------------------------------------------------------------------------------------


def test_the_theme_and_the_rail_labels_are_remembered(make_ui: MakeUi, ui: Ui):
    before = ui.app.shell.railLabels
    ui.app.shell.trigger("theme.light")
    ui.click("rail_labels")
    assert ui.app.shell.railLabels is not before

    after = make_ui()
    assert after.app.shell.railLabels is not before
    assert load_mode() == ThemeMode.LIGHT


def test_the_rail_is_narrower_without_the_names_of_the_pages_and_wide_again_with_them(ui: Ui):
    rail = ui.item("rail")
    ui.app.shell.setRailLabels(True)
    ui.settle()
    wide = rail.width()
    ui.app.shell.setRailLabels(False)
    ui.settle()
    narrow = rail.width()
    assert narrow < wide
    ui.app.shell.setRailLabels(True)
    ui.settle()
    assert rail.width() == wide


def test_the_status_line_shows_what_was_told_and_the_tip_under_the_mouse_on_top(ui: Ui):
    ui.app.shell.tell("Copied.")
    ui.settle()
    assert ui.text("status") == "Copied."

    button = ui.item("revert_button")
    MOUSE.mouseMove(ui.window, ui.center(button))
    ui.wait_until(lambda: ui.app.shell.hoverTip != "")
    assert ui.app.shell.hoverTip == first_paragraph(ui.app.shell.hoverTip)
    MOUSE.mouseMove(ui.window, ui.center(ui.item("page_slots")))
    ui.wait_until(lambda: ui.app.shell.hoverTip == "")
    assert ui.text("status") == "Copied."


def test_an_error_nobody_caught_goes_to_the_status_line(ui: Ui):
    errors.report(ZeroDivisionError, ZeroDivisionError("division by zero"), None)

    assert ui.app.shell.statusText == messages.error_raised("ZeroDivisionError: division by zero")


# -- the preview --------------------------------------------------------------------------------------------------


def test_the_preview_control_chooses_where_the_changes_show(ui: Ui):
    shell = ui.app.shell
    places = {place["value"]: place for place in shell.bar["places"]}
    assert set(places) == {"gui", "device", "off"}
    assert places["off"]["enabled"]
    # without a daemon neither the device nor the twin can show it: the reason leads the tip
    assert not places["device"]["enabled"]
    assert "\n\n" in places["device"]["tip"]

    shell.setPlace("off")
    assert shell.live_preview.place == Place.OFF
    assert [place["checked"] for place in shell.bar["places"]] == [False, False, True]


def test_the_preview_control_is_one_switch_with_a_thumb_under_the_place(ui: Ui):
    ui.app.editor.document.set(("behavior", "max_volume"), 90)
    ui.app.editor.edited()
    ui.settle()
    assert ui.shows("preview")
    # one of a row of buttons, as Select and Play: the thumb is under the place picked
    ui.click("place_off")
    assert ui.app.shell.live_preview.place == Place.OFF
    group = ui.item("place")
    thumb = next(child for child in group.childItems() if child.objectName() == "thumb")
    assert thumb.x() == ui.item("place_off").x() + group.property("inset")
    # without a daemon the device can't show it: its button can't be pressed and says why
    device = ui.item("place_device")
    assert not device.isEnabled()
    assert "\n\n" in str(device.property("tip"))


def test_the_thumb_and_the_hover_of_a_segment_follow_the_outline_of_the_frame(ui: Ui):
    group = ui.item("hands")
    thumb = next(child for child in group.childItems() if child.objectName() == "thumb")
    inset = group.property("inset")
    # a pixel inside the border, as round as the frame there
    assert inset == 2  # the border, and a pixel
    assert thumb.y() == inset
    assert thumb.height() == group.height() - 2 * inset
    assert thumb.property("radius") == group.property("radius") - inset
    play = ui.item("modePlay")
    assert play.property("background").property("radius") == thumb.property("radius")
    assert play.height() == thumb.height()


# -- the problems -------------------------------------------------------------------------------------------------


def test_the_problems_button_lists_what_the_daemon_would_not_take(ui: Ui):
    ui.app.editor.document.set(("behavior", "max_volume"), 999)
    ui.app.editor.edited()
    ui.settle()
    shell = ui.app.shell
    assert shell.problems
    assert ui.shows("problems_button")

    shell.pickProblem(0)

    assert ui.app.page == "settings"


def test_an_unknown_option_is_removed_by_its_click(ui: Ui):
    ui.app.editor.document.set(("behavior", "nonsense"), 1)
    ui.app.editor.edited()
    ui.settle()
    texts = ui.app.shell.problems
    assert any("unknown option, click to remove it" in text for text in texts)

    ui.app.shell.pickProblem(next(i for i, text in enumerate(texts) if "unknown option" in text))

    assert ui.app.editor.document.get(("behavior", "nonsense"), None) is None


# -- the popovers -------------------------------------------------------------------------------------------------


def test_the_sound_server_popover_lists_what_was_read_and_reads_again(ui: Ui):
    ui.click("audio_pill")
    assert is_open(ui, "audio_details")
    details = ui.app.shell.sound.details
    assert details.heading == "Sound server"  # pyright: ignore[reportAttributeAccessIssue]
    assert details.headerActions == ["Read again"]  # pyright: ignore[reportAttributeAccessIssue]
    title = next(item for item in ui.all_items() if item.objectName() == "popover_title" and item.isVisible())
    assert title.isAncestorOf(ui.item("details_header_0"))

    loaded: list[int] = []
    ui.app.shell.sound.loader.load = lambda: loaded.append(1)  # type: ignore[method-assign]
    details.header(0)  # pyright: ignore[reportAttributeAccessIssue]
    assert loaded == [1]


def test_a_second_click_on_a_pill_closes_its_popover_and_a_click_elsewhere_too(ui: Ui):
    ui.click("audio_pill")
    assert is_open(ui, "audio_details")
    # the press on the pill leaves the popover to the pill: closed by the press, the click would open it again
    ui.click("audio_pill")
    ui.settle()
    assert not is_open(ui, "audio_details")

    ui.click("audio_pill")
    assert is_open(ui, "audio_details")
    ui.click("service_pill")
    ui.settle()
    assert not is_open(ui, "audio_details")


def test_a_sound_server_that_does_not_answer_says_so(ui: Ui):
    ui.app.shell.sound._failed("No connection")  # pyright: ignore[reportPrivateUsage]
    ui.settle()

    assert ui.app.shell.bar["audio"]["text"].startswith("Sound server not reachable")


def test_the_changes_pill_names_the_file(ui: Ui, path: Path):
    ui.click("changes_pill")

    assert is_open(ui, "changes_details")
    entries = ui.app.shell.changes_details._content.entries  # pyright: ignore[reportAttributeAccessIssue,reportPrivateUsage]
    rows = [entry for entry in entries if isinstance(entry, Entry)]
    assert [entry.title for entry in rows][:2] == ["Device", "File"]
    assert rows[1].path == str(path)


# -- the trial daemon ---------------------------------------------------------------------------------------------


def sleeper() -> QProcess:
    process = QProcess()
    process.start("sleep", ["30"])
    assert process.waitForStarted()
    return process


def test_a_trial_daemon_starts_restarts_and_ends_with_the_window(make_ui: MakeUi):
    started: list[QProcess] = []

    def launch(path: Path) -> QProcess:
        started.append(sleeper())
        return started[-1]

    ui = make_ui(extra={"launch_trial": launch})
    shell = ui.app.shell
    shell.hosting.try_without_device()
    assert shell.hosting.trying is started[0]
    assert shell.statusText == messages.TRIAL_STARTING
    # a second one is no use
    shell.hosting.try_without_device()
    assert len(started) == 1

    shell.hosting.restart_daemon()
    assert shell.statusText == messages.TRIAL_STOPPING
    ui.wait_until(lambda: len(started) == 2)
    assert shell.hosting.trying is started[1]
    assert shell.statusText == messages.TRIAL_AGAIN
    assert shell.hosting.restart_reason() is None

    # the window ends: so does the daemon
    assert shell.closeAllowed()
    assert shell.hosting.trying is None
    assert started[1].state() == QProcess.ProcessState.NotRunning


def test_a_trial_daemon_that_ends_by_itself_is_told(make_ui: MakeUi):
    process = QProcess()

    def launch(path: object) -> QProcess:
        # started as the shell starts it: under load, one started before the window could end before it listens
        process.start("sh", ["-c", "sleep 0.5; exit 3"])
        return process

    ui = make_ui(extra={"launch_trial": launch})
    ui.app.shell.hosting.try_without_device()

    ui.wait_until(lambda: ui.app.shell.hosting.trying is None, timeout=10000)

    assert ui.app.shell.statusText == messages.trial_ended(3)


def test_without_a_daemon_it_can_not_be_restarted(ui: Ui):
    ui.app.shell.daemon = None
    assert ui.app.shell.hosting.restart_reason() == "No daemon runs now."


# -- closing ------------------------------------------------------------------------------------------------------


def test_closing_with_changes_asks_and_cancel_keeps_the_window(ui: Ui, dialogs: FakeDialogs):
    edit(ui)
    dialogs.answer = "cancel"
    assert not ui.app.shell.closeAllowed()
    assert dialogs.shown == ["Save the changes before closing?"]

    dialogs.answer = "save"
    assert ui.app.shell.closeAllowed()
    assert not ui.app.editor.document.modified


# -- the daemon and the virtual device -----------------------------------------------------------------------------


def test_a_restart_reason_names_why_the_daemon_can_not_be_restarted(ui: Ui):
    shell = ui.app.shell
    assert shell.hosting.restart_reason() is None
    assert shell.daemon is not None
    shell.daemon = type(shell.daemon)(shell.daemon.pid, shell.daemon.config, systemd=False)
    assert shell.hosting.restart_reason() is not None
    assert "outside the service" in (shell.hosting.restart_reason() or "")


def test_the_virtual_device_is_saved_into_the_file_and_opened(ui: Ui, path: Path):
    opened: list[int] = []
    ui.app.shell.virtualDeviceOpened.connect(lambda: opened.append(1))

    ui.app.shell.hosting.use_virtual_device()

    assert "virtual = true" in path.read_text()
    assert opened == [1]
    assert ui.app.shell.hosting.hosted is not None
    ui.app.shell.hosting.close_virtual_device()
    assert ui.app.shell.hosting.hosted is None


def test_the_virtual_device_of_another_file_is_not_touched(ui: Ui, path: Path):
    ui.app.shell.daemon = None
    ui.app.shell.hosting.use_virtual_device()

    assert "virtual" not in path.read_text()
    assert ui.app.shell.statusText.startswith("The daemon reads another file")


def test_a_page_that_is_hidden_leaves_the_window_and_comes_back_as_it_was(ui: Ui):
    ui.app.showPage("channels")
    ui.settle()
    holder = next(item for item in ui.all_items() if item.objectName() == "page_channels")
    page = holder.property("item")
    assert any(item.objectName() == "channels_page" for item in ui.all_items())

    ui.app.showPage("slots")
    ui.settle()
    # kept, but out of the tree of items: a window that changes its size doesn't go through it
    assert holder.property("item") is page
    assert page.parentItem() is None
    assert not any(item.objectName() == "channels_page" for item in ui.all_items())

    ui.window.resize(ui.window.width() - 200, ui.window.height())
    ui.app.showPage("channels")
    ui.settle()
    # in its Loader, in the holder
    loader = page.parentItem()
    assert loader is not None
    assert loader.parentItem() is holder
    assert page.width() == holder.property("area").width()


def test_a_panel_keeps_the_least_height_it_says(ui: Ui):
    panel = ui.app.shell.panels.log  # pyright: ignore[reportAttributeAccessIssue]
    # the log asks for its bar and a line: less than the default of a panel
    assert 0 < panel.minimumSize <= 120
    panel.minimumSize = 77.0
    assert panel.minimumSize == 77.0


def test_the_counts_of_the_sound_server_sit_in_the_middle_of_its_pill(ui: Ui):
    pill = ui.item("audio_pill")
    content = pill.property("contentItem")
    middle = content.height() / 2
    for row in content.childItems():
        assert abs(row.y() + row.height() / 2 - middle) <= 0.5  # anchors round to whole pixels


def test_the_icon_of_a_page_has_the_color_of_what_it_edits(ui: Ui):
    # Python names the color, the rail draws the icon in it; Settings edits no one thing and keeps the text's color
    assert [page["hue"] for page in ui.app.pages] == ["slot", "channel", "state", ""]
    colors = THEMES[load_mode()]
    image = ui.grab()

    def drawn(name: str) -> set[str]:
        button = ui.item("rail_" + name)
        corner = button.mapToScene(QPointF(0, 0))
        return {
            image.pixelColor(int(corner.x() + x), int(corner.y() + y)).name()
            for x in range(int(button.width()))
            for y in range(int(button.height()))
        }

    assert colors.slot in drawn("slots")
    assert colors.channel in drawn("channels")
    assert colors.state in drawn("states")
    assert colors.slot not in drawn("settings")


@pytest.mark.parametrize(
    ("page", "name", "top"),
    [
        ("slots", "simulate", True),
        ("slots", "card_1", False),
        ("settings", "settings_nav_behavior", True),
        ("channels", "channels_heading", True),
        ("channels", "entry_card", False),
    ],
)
def test_a_page_starts_where_the_first_button_of_the_rail_does(ui: Ui, page: str, name: str, top: bool):
    # as far from the rail as the first button of the rail is from the top; the first thing as far below the top
    ui.app.showPage(page)
    ui.settle()
    rail, button = ui.item("rail"), ui.item("rail_slots")
    room = button.mapToScene(QPointF(0, 0)).y() - rail.mapToScene(QPointF(0, 0)).y()
    corner = ui.item(name).mapToScene(QPointF(0, 0))
    assert corner.x() - rail.mapToScene(QPointF(rail.width(), 0)).x() == room
    if top:
        assert corner.y() == button.mapToScene(QPointF(0, 0)).y()


def test_a_pane_scrolled_to_its_end_leaves_room_after_its_last_card(ui: Ui):
    ui.app.showPage("slots")
    ui.settle()
    cards = ui.item("cards")
    assert cards.property("contentHeight") > cards.height()
    cards.setProperty("contentY", cards.property("maxY"))
    ui.settle()
    last = ui.item("card_8")
    bottom = last.mapToScene(QPointF(0, last.height())).y()
    end = cards.mapToScene(QPointF(0, cards.height())).y()
    assert end - bottom == cards.property("endRoom")
