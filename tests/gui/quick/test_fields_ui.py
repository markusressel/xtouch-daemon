"""The fields of the forms in QML: each kind of option, edited the way a user does."""

from typing import Any

import pytest
from PyQt6.QtCore import QPointF, Qt, QUrl
from PyQt6.QtQml import QQmlComponent
from PyQt6.QtQuick import QQuickItem

from tests.gui.quick.forms_host import HostUi, host
from tests.gui.quick.test_forms import rows
from tests.support.quick import Ui
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.forms.strips import channel_form, pool_form

OUT = ("channel", "out")


@pytest.fixture
def form(ui: Ui) -> Form:
    result = channel_form(forms_of(ui.app), "output")
    result.retarget(OUT)
    return result


@pytest.fixture
def hosted(ui: Ui, form: Form) -> HostUi:
    return host(ui, form)


def value(ui: Ui, *path: str) -> Any:
    return ui.app.editor.document.get((*OUT, *path))


def test_a_text_is_typed_and_reset(hosted: HostUi, ui: Ui):
    hosted.focus("field_label")
    hosted.item("field_label").setProperty("text", "")
    hosted.type("Desk")
    assert value(ui, "label") == "Desk"
    hosted.click("reset_label")
    assert value(ui, "label") is None
    assert hosted.text("field_label") == ""


def test_a_switch_is_toggled(hosted: HostUi, ui: Ui):
    hosted.click("switch_lit_when_idle")
    assert value(ui, "lit_when_idle") is True
    assert hosted.item("switch_lit_when_idle").property("checked") is True
    hosted.click("reset_lit_when_idle")
    assert value(ui, "lit_when_idle") is None
    assert hosted.item("switch_lit_when_idle").property("checked") is False


def test_a_color_is_picked_from_the_swatches(hosted: HostUi, ui: Ui):
    hosted.click("color_red")
    assert value(ui, "color") == "red"
    assert hosted.item("color_red").property("picked") is True
    assert hosted.item("color_cyan").property("picked") is False


def test_a_choice_is_picked_from_its_list(hosted: HostUi, ui: Ui):
    hosted.click("choice_mute_led")
    hosted.wait_until(lambda: hosted.shows("choice_item_flash"))
    hosted.click("choice_item_flash")
    assert value(ui, "mute_led") == "flash"
    assert hosted.item("choice_mute_led").property("currentText") == "flash"


def test_an_entry_of_devices_is_added_opened_and_removed(hosted: HostUi, ui: Ui):
    assert hosted.shows("entry_device_0")
    hosted.click("add_device")
    hosted.wait_until(lambda: hosted.find("entry_device_1") is not None)
    # a new entry is not in the file until it has something in it
    assert value(ui, "device") == "speaker"
    hosted.click("remove_1")
    hosted.wait_until(lambda: hosted.find("entry_device_1") is None)
    hosted.click("remove_0")
    assert value(ui, "device") is None


def test_entries_of_devices_move_with_the_keys(hosted: HostUi, ui: Ui, form: Form):
    form.setValue("device", [{"device": "speaker"}, {"device": "buds"}])
    hosted.settle()
    hosted.focus("entry_device_0")
    hosted.key(Qt.Key.Key_Down, Qt.KeyboardModifier.ControlModifier)
    assert value(ui, "device") == ["buds", "speaker"]


def test_the_options_of_an_entry_open_one_at_a_time(hosted: HostUi, ui: Ui, form: Form):
    form.setValue("device", [{"device": "speaker"}, {"device": "buds"}])
    hosted.settle()
    hosted.click("edit_0")
    hosted.click("edit_1")
    assert hosted.item("entry_device_1").property("open") is True
    assert hosted.item("entry_device_0").property("open") is False


def test_a_button_part_is_picked_from_its_list(hosted: HostUi, ui: Ui):
    hosted.click("button_rec_led_text")
    hosted.wait_until(lambda: hosted.shows("suggestion_recording"))
    hosted.click("suggestion_recording")
    assert value(ui, "rec") == "recording"


def test_a_part_is_bound_to_a_program(hosted: HostUi, ui: Ui):
    hosted.click("bind_color")
    hosted.wait_until(lambda: hosted.shows("bind_to_program"))
    hosted.click("bind_to_program")
    assert isinstance(value(ui, "color"), dict)
    hosted.click("bind_color")
    hosted.wait_until(lambda: hosted.shows("bind_to_words"))
    hosted.click("bind_to_words")
    assert value(ui, "color") is None


def test_the_bind_button_of_a_choice_sits_beside_its_box(hosted: HostUi):
    # the box of a short choice is drawn wider than its words; the button starts after the box, not inside it
    box, bind = hosted.item("choice_encoder"), hosted.item("bind_encoder")
    assert bind.mapToScene(QPointF(0, 0)).x() >= box.mapToScene(QPointF(box.width(), 0)).x()


def test_rows_show_a_problem_below_them(hosted: HostUi, ui: Ui):
    ui.app.editor.document.set((*OUT, "absent_after"), "soon")
    ui.app.editor.edited()
    hosted.settle()
    assert hosted.shows("problem_absent_after")


def test_a_number_is_typed_stepped_and_cleared(ui: Ui):
    form = pool_form(forms_of(ui.app), "apps")
    form.retarget(("pool", "apps"))
    hosted = host(ui, form)
    hosted.focus("field_hold")
    hosted.item("field_hold").setProperty("text", "")
    hosted.type("2")
    assert ui.app.editor.document.get(("pool", "apps", "hold")) == 2
    hosted.key(Qt.Key.Key_Up)
    assert ui.app.editor.document.get(("pool", "apps", "hold")) == 2.5


def test_a_list_adds_and_removes_chips(ui: Ui):
    form = pool_form(forms_of(ui.app), "apps")
    form.retarget(("pool", "apps"))
    hosted = host(ui, form)
    names = [name for name, row in rows(form).items() if row["spec"]["kind"] == "list"]
    assert names
    name = names[0]
    hosted.focus(f"add_{name}")
    hosted.type("firefox")
    hosted.key(Qt.Key.Key_Return)
    assert "firefox" in (ui.app.editor.document.get(("pool", "apps", name)) or [])
    assert hosted.shows("chip_firefox")
    hosted.click("chip_remove_firefox")
    assert "firefox" not in (ui.app.editor.document.get(("pool", "apps", name)) or [])


def test_a_step_up_from_an_unset_number_without_a_start_goes_to_its_minimum(hosted: HostUi, ui: Ui):
    # a number of the form itself has no `start` (only the columns of a binding have one) and no default
    assert value(ui, "min_volume") is None
    hosted.focus("field_min_volume")
    hosted.key(Qt.Key.Key_Up)
    assert value(ui, "min_volume") == 0


NUMBER = b"""
import QtQuick
import XTouch.Forms
NumberField {
    row: Item {
        property var spec: ({ kind: "number", name: "level", minimum: -5, maximum: %s })
        property QtObject form: QtObject {}
        property var shown: null
        property string placeholder: ""
        property bool problem: false
        property var start: null
        signal valueEdited(var value)
    }
}
"""


def number_field(ui: Ui, maximum: str) -> Any:
    component = QQmlComponent(ui.engine)
    component.setData(NUMBER % maximum.encode(), QUrl("file:///number.qml"))
    field = component.create()
    assert field is not None, component.errors()
    return field


def test_a_maximum_of_zero_is_a_maximum(ui: Ui):
    assert number_field(ui, "0").property("high") == 0
    assert number_field(ui, "null").property("high") == number_field(ui, "null").property("unbounded")


def test_a_problem_leads_to_fields_that_have_no_text(hosted: HostUi, form: Form):
    form.reveal("lit_when_idle")
    hosted.settle()
    assert hosted.item("switch_lit_when_idle").property("activeFocus") is True


def test_a_problem_leads_to_the_field_of_a_list(ui: Ui):
    form = pool_form(forms_of(ui.app), "apps")
    form.retarget(("pool", "apps"))
    hosted = host(ui, form)
    name = next(name for name, row in rows(form).items() if row["spec"]["kind"] == "list")
    form.reveal(name)
    hosted.settle()
    assert hosted.item(f"add_{name}").property("activeFocus") is True


def test_the_suggestions_of_a_list_follow_the_sound_server_while_open(ui: Ui):
    from dataclasses import replace

    from tests.support.audio import stream
    from tests.support.gui import STATE

    form = pool_form(forms_of(ui.app), "apps")
    form.retarget(("pool", "apps"))
    hosted = host(ui, form)
    name = next(
        name for name, row in rows(form).items() if row["spec"]["kind"] == "list" and row["spec"]["suggestKey"] != ""
    )
    context = forms_of(ui.app)
    context.set_audio(STATE)
    hosted.focus(f"add_{name}")
    hosted.wait_until(lambda: hosted.find("suggestion_none") is None and hosted.find("suggestions") is not None)
    context.set_audio(replace(STATE, streams=(*STATE.streams, stream(3, "Mumble", "mumble"))))
    hosted.wait_until(
        lambda: hosted.find("suggestion_mumble") is not None or hosted.find("suggestion_Mumble") is not None
    )


def test_a_chip_sits_in_the_middle_of_the_line_and_its_cross_inside_it(ui: Ui):
    form = pool_form(forms_of(ui.app), "apps")
    form.retarget(("pool", "apps"))
    hosted = host(ui, form)
    name = next(name for name, row in rows(form).items() if row["spec"]["kind"] == "list")
    hosted.focus(f"add_{name}")
    hosted.type("firefox")
    hosted.key(Qt.Key.Key_Return)
    chip, cross, edit = hosted.item("chip_firefox"), hosted.item("chip_remove_firefox"), hosted.item(f"add_{name}")

    def middle(item: QQuickItem) -> float:
        return item.mapToScene(QPointF(0, item.height() / 2)).y()

    assert middle(chip) == middle(edit)
    assert middle(cross) == middle(edit)
    assert cross.mapToScene(QPointF(cross.width(), 0)).x() < chip.mapToScene(QPointF(chip.width(), 0)).x()
    assert cross.property("background").property("radius") == cross.height() / 2


def chips_field(ui: Ui) -> tuple[HostUi, str]:
    form = pool_form(forms_of(ui.app), "apps")
    form.retarget(("pool", "apps"))
    hosted = host(ui, form)
    return hosted, next(name for name, row in rows(form).items() if row["spec"]["kind"] == "list")


def add_chip(hosted: HostUi, name: str, text: str) -> None:
    hosted.focus(f"add_{name}")
    hosted.type(text)
    hosted.key(Qt.Key.Key_Return)
    hosted.settle()


def test_the_chips_are_inside_one_box_that_keeps_its_place(ui: Ui):
    # the box is drawn like a text field: chips added grow it by lines, they never move it or change its width
    hosted, name = chips_field(ui)
    box, edit = hosted.item(f"chips_{name}"), hosted.item(f"add_{name}")
    place = (box.x(), box.y(), box.width(), box.height())
    add_chip(hosted, name, "firefox")
    assert (box.x(), box.y(), box.width(), box.height()) == place
    chip = hosted.item("chip_firefox")
    assert box.isAncestorOf(chip)
    assert box.isAncestorOf(edit)

    # the place to type fills the rest of the line after the chip
    def right(item: QQuickItem) -> float:
        return item.mapToScene(QPointF(item.width(), 0)).x()

    assert edit.mapToScene(QPointF(0, 0)).x() > right(chip)
    assert right(edit) == pytest.approx(right(box) - 3)


def test_a_short_rest_of_the_line_puts_the_place_to_type_on_a_line_of_its_own(ui: Ui):
    hosted, name = chips_field(ui)
    box, edit = hosted.item(f"chips_{name}"), hosted.item(f"add_{name}")
    one_line = box.height()
    for at in range(12):
        add_chip(hosted, name, f"application{at}")
    assert box.height() > one_line
    # the field either fills the rest of its line or the whole line; never a stub
    assert edit.width() >= 140
    last = hosted.item("chip_application11")
    if edit.y() > last.y():
        assert edit.width() == pytest.approx(box.width() - 2 * 3)


def test_backspace_in_the_empty_field_removes_the_last_chip(ui: Ui):
    hosted, name = chips_field(ui)
    add_chip(hosted, name, "firefox")
    add_chip(hosted, name, "mpv")
    hosted.focus(f"add_{name}")
    hosted.key(Qt.Key.Key_Backspace)
    assert (ui.app.editor.document.get(("pool", "apps", name)) or [])[-1:] == ["firefox"]
    hosted.type("x")
    hosted.key(Qt.Key.Key_Backspace)
    assert (ui.app.editor.document.get(("pool", "apps", name)) or [])[-1:] == ["firefox"]
