"""What QML calls on a form and its context: lists of devices, buttons, suggestions, presets, used-by and history."""

from typing import Any

from pytestqt.qtbot import QtBot

from tests.gui.quick.test_forms import out, rows  # noqa: F401  (the fixture)
from xtouch_daemon.gui.quick.app import App
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.forms.form import Form


def suggested(form: Form, key: str, text: str = "", line: dict[str, Any] | None = None) -> list[str]:
    return [row["value"] for row in form.suggestions(key, line or {}, text, "dark")["rows"]]


def test_the_devices_are_suggested_from_the_sound_server(qtbot: QtBot, app: App, out: Form):  # noqa: F811
    qtbot.waitUntil(lambda: bool(forms_of(app).audio().outputs))
    values = suggested(out, "device.device")
    assert "speaker" in values
    assert "buds" in values
    assert suggested(out, "device.device", "bud") == ["buds"]


def test_the_context_edits_tables(app: App):
    context = forms_of(app)
    added = context.tableAdd([{"device": "a"}], -1)
    assert added == {"entries": [{"device": "a"}, {}], "written": [{"device": "a"}], "opened": 1}
    put = context.tablePut([], -1, 1, "device", "a")
    assert put == {"entries": [{}, {"device": "a"}], "written": [{"device": "a"}], "opened": -1}
    assert context.tableMove(put["entries"], 1, 1, -1) == {
        "entries": [{"device": "a"}, {}],
        "written": [{"device": "a"}],
        "opened": 0,
    }
    assert context.tableDrop(put["entries"], -1, 0, 2)["entries"] == [{"device": "a"}, {}]
    assert context.tableRemove(put["entries"], 1, 0)["opened"] == 0
    assert context.tableRemove(put["entries"], 1, 1) == {"entries": [{}], "written": None, "opened": -1}


def test_a_blank_entry_in_the_middle_stays_where_it_is(app: App):
    """A new entry that is still empty is not written, and the ones after it keep their places (and the open one)."""
    context = forms_of(app)
    entries = [{"device": "a"}, {}, {"device": "b"}]
    put = context.tablePut(entries, 2, 2, "label", "B")
    assert put["entries"] == [{"device": "a"}, {}, {"device": "b", "label": "B"}]
    assert put["written"] == [{"device": "a"}, {"device": "b", "label": "B"}]
    assert put["opened"] == 2
    assert context.tableRemove(entries, 2, 0)["opened"] == 1
    assert context.tableSynced(entries, [{"device": "a"}, {"device": "b"}]) == entries
    # what the file has changed from elsewhere: the blank is gone
    assert context.tableSynced(entries, [{"device": "c"}]) == [{"device": "c"}]


def test_a_pick_of_another_profile_brings_its_card(app: App):
    context = forms_of(app)
    picked = context.tablePick([{"device": "hdmi"}], -1, 0, {"card": "alsa_card.pci", "profile": "hdmi-stereo"})
    assert picked["entries"] == [{"device": "hdmi", "card": "alsa_card.pci", "profile": "hdmi-stereo"}]
    assert picked["brought"] is True
    nothing = context.tablePick([{"device": "x"}], -1, 0, {})
    assert (nothing["entries"], nothing["brought"]) == ([{"device": "x"}], False)


def test_a_new_sound_server_state_reaches_the_forms(app: App, out: Form):  # noqa: F811
    from xtouch_daemon.audio.model import AudioState

    context = forms_of(app)
    changes: list[int] = []
    context.audioChanged.connect(lambda: changes.append(1))
    context.set_audio(AudioState())
    assert changes
    assert context.audio() == AudioState()
    assert suggested(out, "device.device") == []


def test_a_binding_remembers_the_options_of_each_mode(out: Form):  # noqa: F811
    kept = out.bindKept({}, "words", {})
    assert kept == {"program": {}, "entity": {"entity": ""}}
    kept = out.bindKept(kept, "program", {"launch": ["a"]})
    kept = out.bindKept(kept, "entity", {"entity": "light.desk"})
    assert out.bindKept(kept, "words", {}) == {"program": {"launch": ["a"]}, "entity": {"entity": "light.desk"}}
