"""The inspector of the page Slots in Qt Quick: its complete map, its parts, the field Shows, the popover of a state."""

from typing import Any

from PyQt6.QtCore import Q_ARG, QMetaObject, QObject, QPoint, QSettings, Qt
from PyQt6.QtTest import QTest

from tests.gui.quick.slots_helpers import page, polish, press, snapshot, tell
from tests.support.quick import Ui
from xtouch_daemon.gui.quick.pages.slots_inspector import BLANK, finished


def info(ui: Ui) -> dict[str, Any]:
    return page(ui).inspector


def commit(field: Any, text: str) -> None:
    """What the field does when its text is accepted, picked or left with the focus."""
    QMetaObject.invokeMethod(field, "commit", Qt.ConnectionType.DirectConnection, Q_ARG("QVariant", text))


def popover_of(ui: Ui) -> QObject:
    """The popover of the states (a popup is no item: it is found by its name in the objects of the window)."""
    found = ui.window.findChild(QObject, "state_popover")
    assert found is not None
    return found


def test_the_inspector_map_has_every_key_in_every_mode(ui: Ui):
    # QML reads these keys with no guard: nothing picked, a slot, a candidate, and a candidate with a place
    assert set(info(ui)) == set(BLANK)
    page(ui).pickSlot(2)
    assert set(info(ui)) == set(BLANK)
    page(ui).pickRow(2, 0)
    assert set(info(ui)) == set(BLANK)
    assert set(info(ui)["place"]) == set(BLANK["place"])
    page(ui).pickRow(3, 0)
    assert set(info(ui)) == set(BLANK)


def test_the_parts_that_follow_from_others_are_worked_out_by_the_backend():
    assert finished({}) == BLANK
    assert finished({"whyLive": True})["statusVisible"] is True
    assert finished({"channel": "x"})["statusVisible"] is True
    assert finished({"hint": "x"})["statusVisible"] is True
    assert finished({})["statusVisible"] is False
    assert finished({"place": {**BLANK["place"], "title": "Look"}})["hasPlace"] is True
    assert finished({})["hasPlace"] is False
    assert finished({"problem": "wrong"})["hasProblem"] is True


def test_the_status_box_shows_while_it_has_something_to_say(ui: Ui):
    # a slot without candidates has a hint
    page(ui).pickSlot(3)
    polish(ui)
    assert info(ui)["whyLive"] is False
    assert info(ui)["statusVisible"] is True
    assert ui.shows("status_box")
    # a candidate says where its channel is used
    page(ui).pickRow(1, 0)
    assert info(ui)["channel"] != ""
    assert ui.shows("status_box")
    page(ui).unpick()
    assert info(ui)["statusVisible"] is False


def test_a_crumb_shows_what_the_backend_picked_and_a_click_does_not_toggle_it(ui: Ui):
    slots = page(ui)
    slots.pickRow(2, 0)
    polish(ui)
    crumb = ui.item("crumb_c0")
    assert crumb.property("picked") is True
    assert crumb.property("checkable") is False
    # a click on the one picked picks the slot alone: the crumb follows the backend, whatever the click did
    ui.click("crumb_c0")
    assert slots.candidate == -1
    assert ui.item("crumb_c0").property("picked") is False
    ui.click("crumb_c1")
    assert slots.candidate == 1
    assert ui.item("crumb_c1").property("picked") is True
    assert ui.item("crumb_c0").property("picked") is False
    assert str(ui.item("crumb_c1").property("tip")).startswith("Candidate 2 of")


def test_simulate_shows_what_is_and_a_click_does_not_toggle_it(ui: Ui):
    slots = page(ui)
    tell(ui, snapshot((0, 1, None)))
    button = ui.item("simulate")
    assert button.property("checkable") is False
    assert button.property("checked") is False
    press(ui, "simulate")
    assert slots.simulating is True
    assert button.property("checked") is True
    press(ui, "simulate")
    assert slots.simulating is False
    assert button.property("checked") is False


def test_the_field_shows_changes_the_candidate_only_on_a_real_edit(ui: Ui):
    slots = page(ui)
    slots.pickRow(2, 0)
    polish(ui)
    field = ui.item("shows_field")
    assert field.property("editText") == "browser"
    edits: list[object] = []
    ui.app.editor.changed.connect(edits.append)
    # what it shows already is no edit, however the field ends (accepted, left with the focus, a pick of the list)
    commit(field, "browser")
    assert edits == []
    # a text that differs is one edit
    commit(field, "out")
    assert info(ui)["shows"] == "out"
    assert len(edits) == 1
    # and the same text again, as the focus leaving the field does after an accept, is none
    commit(field, "out")
    assert len(edits) == 1
    # another candidate: the field shows what that one shows, not what was typed
    field.setProperty("editText", "typed")
    slots.pickRow(2, 1)
    assert field.property("editText") == "auto"


def test_the_popover_of_a_state_opens_at_its_button_and_a_second_press_closes_it(ui: Ui):
    ui.app.editor.document.set(("state", "gaming"), {"mode": True, "processes": ["steam"]})
    ui.app.editor.edited()
    tell(ui, snapshot((0, 1, None)))
    press(ui, "state_call")
    popover = popover_of(ui)
    assert popover.property("visible") is True
    assert popover.property("stateKey") == "call"
    press(ui, "state_gaming")
    assert popover.property("visible") is True
    assert popover.property("stateKey") == "gaming"
    press(ui, "state_gaming")
    assert popover.property("visible") is False


def test_the_popover_of_a_state_follows_the_daemon_while_it_is_open(ui: Ui):
    tell(ui, snapshot((0, 1, None)))
    press(ui, "state_call")
    popover = popover_of(ui)
    assert popover.property("info")["entries"][0]["status"] == "on"
    tell(ui, snapshot((0, 1, None), call=False))
    assert popover.property("visible") is True
    entry = popover.property("info")["entries"][0]
    assert entry["status"] == "off"
    # the text is rich text from the backend: QML does not guess which it is
    assert "markup" in entry


def test_the_share_of_the_panes_is_kept_for_the_next_start(ui: Ui):
    pane: Any = page(ui).pane
    assert pane.share == 0.55
    pane.share = 0.4
    pane.keep()
    assert float(QSettings().value("split/slots")) == 0.4  # pyright: ignore[reportArgumentType]
    pane.share = 2
    assert pane.share == 0.4


def test_the_handle_between_the_cards_and_the_inspector_moves_them(ui: Ui):
    pane: Any = page(ui).pane
    start = ui.center(ui.item("pane_grab"))
    mouse: Any = QTest
    mouse.mousePress(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    mouse.mouseMove(ui.window, start + QPoint(-60, 0))
    mouse.mouseRelease(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start + QPoint(-60, 0))
    ui.settle()
    assert pane.share < 0.55
    assert float(QSettings().value("split/slots")) == pane.share  # pyright: ignore[reportArgumentType]


def test_the_chips_of_a_row_stay_the_same_items_while_their_content_does(ui: Ui):
    tell(ui, snapshot((0, 1, None)))
    polish(ui)
    before = ui.items("chip")
    assert before
    # which candidate shows changes, the chips do not: none is made anew
    tell(ui, snapshot((1, 0, None)))
    polish(ui)
    assert ui.items("chip") == before


def test_the_status_box_says_why_the_slot_shows_its_candidate(ui: Ui):
    tell(ui, snapshot((0, 0, 0)))
    page(ui).pickRow(1, 0)
    polish(ui)
    assert info(ui)["whyLive"] is True
    assert ui.text("why_heading") == info(ui)["whyHeading"]
    assert ui.item("why_steps").height() > 0
