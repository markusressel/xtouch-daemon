"""
The previews of the controls in the forms in Qt Quick: the
group of the options about a part of the strip has a drawing of the part that plays what the options do, following
the values of the form.
"""

from typing import Any

import pytest
from PyQt6.QtCore import QPointF

from tests.gui.quick.forms_host import host
from tests.support.quick import Ui
from xtouch_daemon.gui.domain.changes import Change, Scope
from xtouch_daemon.gui.quick.device.part import PartPreviewModel
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.forms.strips import channel_form, pool_form


@pytest.fixture
def out(ui: Ui) -> Form:
    form = channel_form(forms_of(ui.app), "output")
    form.retarget(("channel", "out"))
    form.active = True
    return form


def model_of(form: Form, part: str) -> PartPreviewModel:
    model = form.previewModel(part)
    assert isinstance(model, PartPreviewModel)
    return model


def previewed(form: Form) -> list[str]:
    """The parts the groups of a form have a preview of, in the order of the device."""
    rows: Any = form.rows
    found: list[str] = []
    for _key, spec, _info in rows.rows:
        if spec["preview"] and spec["preview"] not in found:
            found.append(spec["preview"])
    return found


def test_the_options_of_a_part_have_a_preview(ui: Ui, out: Form):
    assert previewed(out) == ["encoder", "display", "buttons", "fader"]
    display = model_of(out, "display")
    assert display.captionText == "Plays: label and volume"
    state = display.frames[0].state
    assert state.text == ("Speaker", "60%")
    assert state.color == "cyan"
    # the preview of a part stays the same one
    assert out.previewModel("display") is display
    # people have no encoder; the groups without a part have no preview
    people = pool_form(forms_of(ui.app), "people")
    people.retarget(("pool", "people"))
    assert previewed(people) == ["display", "buttons", "fader"]
    assert [frame.caption for frame in model_of(people, "buttons").frames] == [
        "There: all dark",
        "Muted by you: Mute",
    ]


def test_a_preview_follows_the_values_in_the_form(ui: Ui, out: Form):
    buttons = model_of(out, "buttons")
    before = buttons.frames
    assert buttons.frames[0].caption == "Audio plays: all dark"

    out.setValue("solo", "playing")

    assert buttons.frames != before
    assert buttons.frames[0].caption == "Audio plays: Solo"
    assert buttons.index == 0
    # a value changed from elsewhere in the file, too
    path = ("channel", "out", "solo")
    ui.app.editor.document.set(path, "muted")
    ui.app.editor.edited(Change(Scope.VALUE, path))
    assert buttons.frames[0].caption != "Audio plays: Solo"


def test_a_form_in_the_window_has_a_preview_per_group_with_a_part(ui: Ui, out: Form):
    window = host(ui, out)
    window.window.resize(900, 2400)
    window.settle()
    assert len(window.items("partPreview")) == 4
    assert not window.shows("part_preview_placeholder")
    drawings = window.items("partDrawing")
    assert [item.property("model") for item in drawings] == [out.previewModel(part) for part in previewed(out)]
    # their buttons go through the steps of their parts
    for button in window.items("partNext"):
        window.click(button)
    assert [model_of(out, part).index for part in previewed(out)] == [1, 1, 1, 1]


def test_the_option_in_focus_shows_in_the_preview_of_its_group(ui: Ui, out: Form):
    fader = model_of(out, "fader")
    window = host(ui, out)
    window.window.resize(900, 2400)
    window.settle()
    assert fader.captionText.startswith("Bottom")

    window.focus("field_max_volume")
    assert fader.captionText.startswith("Top")
    window.focus("field_min_volume")
    assert fader.captionText.startswith("Bottom")
    # the steps of the preview take the focus without leaving their step
    window.click(window.items("partNext")[-1])  # the fader and meter
    assert fader.index == 1


def test_a_preview_beside_its_options_stays_in_view_within_its_group(ui: Ui):
    # bound to programs, the fader and the meter have many rows: the group is much taller than its preview
    ui.app.editor.document.set(
        ("channel", "screen"),
        {"type": "custom", "meter": {"watch": "level --follow"}, "fader": {"set": "set {value}", "poll": "get"}},
    )
    form = channel_form(forms_of(ui.app), "custom")
    form.retarget(("channel", "screen"))
    window = host(ui, form)
    window.settle()
    flick = window.item("host_flick")
    # the fader and meter: the last group with one
    preview = [item for item in window.items("groupPreview") if item.property("active")][-1]
    first = window.item("row_meter")

    def top(item: Any) -> float:
        return item.mapToItem(flick, QPointF(0, 0)).y()

    flick.setProperty("contentY", top(first) + flick.property("contentY") + 300)
    window.settle()
    # the group's start went up out of view; the preview stays at the top of the window
    assert top(first) < -200
    assert 0 <= top(preview) <= 40

    flick.setProperty("contentY", flick.property("contentHeight"))
    window.settle()
    # past its group, it stays at the end of it
    assert top(preview) < 0
