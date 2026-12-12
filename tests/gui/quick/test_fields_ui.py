"""The fields of the forms in QML: each kind of option, edited the way a user does."""

from typing import Any

import pytest
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtQml import QQmlComponent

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


def test_a_button_part_is_picked_from_its_list(hosted: HostUi, ui: Ui):
    hosted.click("button_rec_led_text")
    hosted.wait_until(lambda: hosted.shows("suggestion_recording"))
    hosted.click("suggestion_recording")
    assert value(ui, "rec") == "recording"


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


def test_a_command_is_one_line_that_is_written_when_left(ui: Ui):
    document = ui.app.editor.document
    document.set(
        ("channel", "screen"), {"type": "custom", "fader": {"set": ["brightness", "-d", "Display 2", "{value}"]}}
    )
    form = channel_form(forms_of(ui.app), "custom")
    form.retarget(("channel", "screen"))
    hosted = host(ui, form)
    edit = hosted.item("command_set")
    # a list shows as the line that splits back into it
    assert edit.property("text") == "brightness -d 'Display 2' {value}"
    hosted.focus("command_set")
    hosted.key(Qt.Key.Key_End)
    hosted.type(" -q")
    assert document.get(("channel", "screen", "fader", "set")) == ["brightness", "-d", "Display 2", "{value}"]
    hosted.key(Qt.Key.Key_Return)
    assert document.get(("channel", "screen", "fader", "set")) == "brightness -d 'Display 2' {value} -q"


def test_a_custom_channel_without_targets_says_what_its_parts_control(ui: Ui):
    mute = {"press": {"run": "blackout toggle"}}
    ui.app.editor.document.set(("channel", "screen"), {"type": "custom", "fader": {"set": "x {value}"}, "mute": mute})
    form = channel_form(forms_of(ui.app), "custom")
    form.retarget(("channel", "screen"))
    hosted = host(ui, form)
    text = rows(form)["targets"]["info"]["placeholder"]
    assert text.startswith("None: the fader and Mute name what they control")
    assert hosted.shows("empty_targets")
    ui.app.editor.document.set(("channel", "screen", "targets"), [{"name": "Right", "value": "DP-2"}])
    form.refresh()
    hosted.settle()
    assert rows(form)["targets"]["info"]["placeholder"] == ""
    assert not hosted.shows("empty_targets")


def test_a_program_of_a_button_shows_its_kind_and_its_command_line_below(ui: Ui):
    document = ui.app.editor.document
    document.set(("channel", "screen"), {"type": "custom"})
    form = channel_form(forms_of(ui.app), "custom")
    form.retarget(("channel", "screen"))
    hosted = host(ui, form)
    hosted.focus("button_mute_press_text")
    hosted.type("run: blackout toggle")
    hosted.key(Qt.Key.Key_Return)
    hosted.settle()
    assert document.get(("channel", "screen", "mute")) == {"press": {"run": ["blackout", "toggle"]}}
    # the kind and the line in one field, the list hidden
    assert hosted.item("button_mute_press_kind_label").property("text") == "run"
    assert not hosted.shows("button_mute_press_text")
    line = hosted.item("button_mute_press_command")
    assert line.property("text") == "blackout toggle"
    hosted.focus(line)
    hosted.key(Qt.Key.Key_End)
    hosted.type(" -d {target}")
    hosted.key(Qt.Key.Key_Return)
    hosted.settle()
    assert document.get(("channel", "screen", "mute", "press")) == {"run": ["blackout", "toggle", "-d", "{target}"]}
    # another program from the list of the kind keeps the line
    hosted.click("button_mute_press_kind")
    hosted.settle()
    hosted.click("suggestion_launch:")
    hosted.settle()
    assert document.get(("channel", "screen", "mute", "press")) == {"launch": ["blackout", "toggle", "-d", "{target}"]}
    # its label: a name of your own, typed
    hosted.focus("button_mute_label_text")
    hosted.type("Black")
    hosted.key(Qt.Key.Key_Return)
    hosted.settle()
    assert document.get(("channel", "screen", "mute", "label")) == "Black"


def test_the_watch_or_the_poll_of_a_binding_is_one_field_and_every_is_for_a_poll(ui: Ui):
    document = ui.app.editor.document
    document.set(("channel", "screen"), {"type": "custom", "meter": {"watch": "level --follow"}})
    form = channel_form(forms_of(ui.app), "custom")
    form.retarget(("channel", "screen"))
    hosted = host(ui, form)
    assert hosted.item("feed_feed_kind_label").property("text") == "watch"
    assert hosted.item("command_feed").property("text") == "level --follow"
    assert not hosted.shows("field_every")
    # the help is the one of the kind: what the meter does with the lines
    assert rows(form)["meter"]["info"]["feed"]["help"].startswith(
        "A program that runs all the time and prints a number"
    )
    hosted.click("feed_feed_kind")
    hosted.settle()
    hosted.click("suggestion_poll:")
    hosted.settle()
    assert document.get(("channel", "screen", "meter")) == {"poll": "level --follow"}
    assert hosted.shows("field_every")
    form.refresh()
    assert rows(form)["meter"]["info"]["feed"]["help"].startswith(
        "A program that runs to its end every `every` seconds"
    )
