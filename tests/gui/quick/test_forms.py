"""The forms made from the models: the rows of a channel, values in place, reset, retargeting and problems."""

from typing import Any

import pytest

from xtouch_daemon.gui.quick.app import App
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.forms.strips import channel_form


def rows(form: Form) -> dict[str, dict[str, Any]]:
    """The rows of a form by option name: their `spec` and their `info`."""
    model: Any = form.rows
    return {spec["name"]: {"spec": spec, "info": info} for _key, spec, info in model.rows}


@pytest.fixture
def out(app: App) -> Form:
    form = channel_form(forms_of(app), "output")
    form.retarget(("channel", "out"))
    form.active = True
    return form


def test_a_form_has_a_row_per_option(out: Form):
    names = list(rows(out))
    assert "device" in names
    assert rows(out)["label"]["spec"]["kind"] == "text"
    assert rows(out)["lit_when_idle"]["spec"]["kind"] == "switch"
    assert rows(out)["color"]["spec"]["kind"] == "binding"


def test_a_value_shows_in_place_without_new_rows(app: App, out: Form):
    model: Any = out.rows
    inserted: list[int] = []
    model.rowsInserted.connect(lambda *_: inserted.append(1))
    model.rowsRemoved.connect(lambda *_: inserted.append(1))
    out.setValue("absent_after", 1.5)
    assert app.editor.document.get(("channel", "out", "absent_after")) == 1.5
    assert rows(out)["absent_after"]["info"]["value"] == 1.5
    assert inserted == []


def test_loading_does_not_write_back(app: App, out: Form):
    before = app.editor.history.can_undo if hasattr(app.editor.history, "can_undo") else None
    out.refresh()
    out.retarget(("channel", "out"))
    assert app.editor.document.get(("channel", "out", "absent_after")) is None
    if before is not None:
        assert app.editor.history.can_undo == before


def test_a_reset_unsets_the_option(app: App, out: Form):
    out.setValue("absent_after", 1.5)
    assert rows(out)["absent_after"]["info"]["set"] is True
    out.reset("absent_after")
    assert app.editor.document.get(("channel", "out", "absent_after")) is None
    assert rows(out)["absent_after"]["info"]["set"] is False


def test_a_form_retargets_to_another_channel(app: App, out: Form):
    app.editor.add_channel("output", {"absent_after": 7})
    other = [name for name in app.editor.document.get(("channel",)) if name != "out"][-1]
    out.retarget(("channel", other))
    assert rows(out)["absent_after"]["info"]["value"] == 7
    assert out.base == ("channel", other)


def test_an_inactive_form_waits_with_its_changes(app: App, out: Form):
    out.active = False
    app.editor.document.set(("channel", "out", "absent_after"), 9)
    app.editor.edited()
    assert rows(out)["absent_after"]["info"]["value"] != 9
    out.active = True
    assert rows(out)["absent_after"]["info"]["value"] == 9


def test_a_problem_shows_on_its_row(app: App, out: Form):
    app.editor.document.set(("channel", "out", "absent_after"), "soon")
    app.editor.edited()
    assert rows(out)["absent_after"]["info"]["problems"]
