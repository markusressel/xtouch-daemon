"""The logic behind the fields: lists of tables, buttons, bindings, used-by and history bars, in words and as data."""

from typing import Any

from tests.gui.quick.test_forms import out, rows  # noqa: F401  (the fixture)
from xtouch_daemon.gui.quick.forms import tables
from xtouch_daemon.gui.quick.forms.binding import feed_of, hidden_columns, with_feed
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.pages.usage import used_by

# -- lists of tables ------------------------------------------------------------------------------------------------


def test_put_adds_entries_up_to_the_index_and_removes_a_none():
    entries = tables.put([], 1, "device", "speaker")
    assert entries == [{}, {"device": "speaker"}]
    assert tables.put(entries, 1, "device", None) == [{}, {}]


def test_removing_and_committing_entries():
    entries = [{"device": "a"}, {}, {"device": "c"}]
    assert tables.remove(entries, 0) == [{}, {"device": "c"}]
    assert tables.committed(entries) == [{"device": "a"}, {"device": "c"}]
    assert tables.committed([{}]) is None


def test_devices_are_written_as_names_while_they_have_nothing_else():
    assert tables.written([{"device": "a"}]) == ("a", None)
    assert tables.written([{"device": "a"}, {"device": "b"}]) == (["a", "b"], None)
    assert tables.written([{"device": "a", "label": "A"}]) == (None, [{"device": "a", "label": "A"}])
    assert tables.written([{}]) == (None, None)


def test_devices_are_read_from_names_or_tables():
    assert tables.entries_of("a", None) == [{"device": "a"}]
    assert tables.entries_of(["a", "b"], None) == [{"device": "a"}, {"device": "b"}]
    assert tables.entries_of("x", [{"device": "y", "label": "Y"}]) == [{"device": "y", "label": "Y"}]
    assert tables.entries_of(None, None) == []


def test_an_entry_says_what_it_is():
    title, lines = tables.summary(
        {"device": "speaker", "label": "Desk", "min_volume": 10, "max_volume": 80}, lambda *_: ""
    )
    assert title == "Desk"
    assert lines == ["speaker", "Volume 10 – 80 %"]
    assert tables.summary({}, lambda *_: "") == ("New", [])
    # a target of a custom channel: its name, its value below
    assert tables.summary({"name": "Right", "value": "DisplayPort-2"}, lambda *_: "") == ("Right", ["DisplayPort-2"])
    assert tables.summary({"device": "d", "profile": "hdmi"}, lambda *_: "")[1] == [
        'Switches its sound card to "hdmi" first'
    ]
    assert tables.summary({"device": "d", "max_volume": 50}, lambda *_: "")[1] == ["Volume up to 50 %"]
    assert tables.summary({"device": "d", "min_volume": 5}, lambda *_: "")[1] == ["Volume from 5 %"]


# -- used by and history --------------------------------------------------------------------------------------------


def test_used_by_marks_strips_and_names_the_rest():
    result = used_by(["slot 2", "controls 5", "pool games"], "Nothing uses it")
    uses = {strip["slot"]: strip["use"] for strip in result["strips"]}
    assert uses[2] == "shows"
    assert uses[5] == "controls"
    assert uses[1] == "none"
    assert result["rest"] == "pool games"
    assert result["anyStrip"] is True


def test_used_by_nothing_says_so():
    result = used_by([], "Nothing uses it")
    assert result["rest"] == "Nothing uses it"
    assert result["title"] is False
    assert result["anyStrip"] is False


# -- buttons and bindings, through a form ---------------------------------------------------------------------------


def test_a_button_alone_with_its_led_is_the_short_form(out: Form):  # noqa: F811
    logic: Any = out._buttons("rec")  # pyright: ignore[reportPrivateUsage]
    assert logic is not None
    assert logic.value({"press": "", "led": "muted"}, {}) == "muted"
    assert logic.value({"press": "mute_others", "led": "muted"}, {}) == {"press": "mute_others", "led": "muted"}
    assert logic.value({}, {}) is None


def test_a_program_typed_in_a_button_becomes_a_table(out: Form):  # noqa: F811
    logic: Any = out._buttons("rec")  # pyright: ignore[reportPrivateUsage]
    value = logic.value({"press": "run: notify-send hi there", "led": ""}, {})
    assert value == {"press": {"run": ["notify-send", "hi", "there"]}}
    texts, kept = logic.load(value)
    assert texts["press"] == "run: notify-send hi there"
    assert "press" in kept


def test_a_service_keeps_its_other_options_when_its_name_changes(out: Form):  # noqa: F811
    logic: Any = out._buttons("rec")
    kept = {"press": {"service": "light.toggle", "entity": "light.desk"}}
    value = logic.value({"press": "service: light.turn_on", "led": ""}, kept)
    assert value == {"press": {"service": "light.turn_on", "entity": "light.desk"}}


def test_the_parts_of_a_button_have_items_and_meanings(out: Form):  # noqa: F811
    logic: Any = out._buttons("rec")
    view = logic.view({"press": "", "led": ""}, {})
    assert [part["name"] for part in view["parts"]] == [column.name for column in logic.columns]
    press = view["parts"][0]
    assert press["items"]
    assert press["placeholder"].startswith("default")


def test_a_binding_has_a_watch_or_a_poll_never_both():
    table = {"set": "x {value}", "watch": ["get", "--follow"]}
    assert feed_of(table) == {"kind": "watch", "line": "get --follow", "help": ""}
    assert hidden_columns(table) == ["every"]
    # another kind takes the line, the other one goes
    polled = with_feed(table, "poll", "get")
    assert polled == {"set": "x {value}", "poll": "get"}
    assert hidden_columns(polled) == []
    # back to a watch: `every` goes with the poll
    assert with_feed({**polled, "every": 5}, "watch", "get --follow") == {"set": "x {value}", "watch": "get --follow"}
    assert with_feed(table, "watch", "  ") == {"set": "x {value}"}
    assert feed_of({}) == {"kind": "watch", "line": "", "help": ""}
