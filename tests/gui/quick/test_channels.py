"""The page Channels in Qt Quick: the list, picking, add, duplicate, rename, remove, the keys, the forms and used-by."""

import re
from typing import Any

from PyQt6.QtCore import QPointF, QRect
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQuick import QQuickItem

from tests.support.quick import Ui
from xtouch_daemon.gui.quick.app import App
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.pages.channels import ChannelsPage


def page(ui: Ui) -> ChannelsPage:
    """The backend of the page Channels, shown."""
    ui.app.showPage("channels")
    ui.settle()
    channels = ui.app.channels
    assert isinstance(channels, ChannelsPage)
    return channels


def backend(app: App) -> ChannelsPage:
    """The backend of the page Channels, without the window."""
    app.showPage("channels")
    channels = app.channels
    assert isinstance(channels, ChannelsPage)
    return channels


def listed(channels: ChannelsPage) -> list[dict[str, Any]]:
    """The rows of the list (with the titles of the groups)."""
    return [dict(values) for _, values in channels.entries.rows]  # pyright: ignore[reportAttributeAccessIssue]


def entries(channels: ChannelsPage) -> list[dict[str, Any]]:
    """The rows of the list without the titles of the groups."""
    return [row for row in listed(channels) if row["kind"] != "header"]


def rows(form: Form) -> dict[str, dict[str, Any]]:
    model: Any = form.rows
    return {spec["name"]: {"spec": spec, "info": info} for _key, spec, info in model.rows}


def plain(markup: str) -> str:
    """Rich text without its tags."""
    return re.sub(r"<[^>]*>", "", markup)


def field(ui: Ui, name: str) -> QQuickItem:
    """The field named `name` that shows (the forms of other types are there, hidden)."""
    found = ui.items(name)
    assert found, f"no field {name!r} shows"
    return found[0]


def clipboard() -> str:
    board = QGuiApplication.clipboard()
    assert board is not None
    return board.text()


def test_the_list_has_the_channels_then_the_pools(ui: Ui):
    channels = page(ui)
    assert [(row["kind"], row["title"]) for row in listed(channels)] == [
        ("header", "Channels: one strip each"),
        ("channel", "Speaker  ·  out"),
        ("channel", "Browser  ·  browser"),
        ("header", "Pools: a member for each slot that names them"),
        ("pool", "Applications"),
        ("pool", "People"),
        ("pool", "Devices"),
        ("pool", "Auto"),
    ]
    assert ui.shows("channel_list")
    assert ui.shows("entry_channel:out")
    assert ui.shows("header_header:pools")
    # what each is used by, in words, under its name
    assert plain(entries(channels)[0]["below"]) == "slot 1"
    assert plain(entries(channels)[1]["below"]) == "slot 2"


def test_used_by_shows_the_slots_that_show_the_channel(ui: Ui):
    channels = page(ui)
    assert channels.inspector["where"] == ["slot 1"]
    assert ui.item("used_by_1").property("used") is True
    assert ui.item("used_by_2").property("used") is False
    ui.click("entry_channel:browser")
    assert ui.item("used_by_2").property("used") is True


def test_a_click_in_the_menu_adds_a_channel(ui: Ui):
    channels = page(ui)
    ui.click("entry_add")
    ui.click("menu_type:custom")
    assert not ui.shows("menu_type:output")
    assert channels.selection == ("channel", "custom")
    assert ui.app.editor.document.get(("channel", "custom")) == {"type": "custom"}
    # a custom channel has a form too
    assert "form_custom" in [item.objectName() for item in ui.items("form_custom")]


def test_a_device_of_the_sound_server_adds_a_channel_for_it(ui: Ui):
    channels = page(ui)
    ui.wait_until(lambda: bool(channels.context.audio().outputs), timeout=10_000)
    ui.click("entry_add")
    ui.click("menu_Outputs")
    # the children open under the entry; picking one is the action the menu emits
    ui.wait_until(lambda: bool(ui.items("menu_device:output:buds")), timeout=10_000)
    channels.add("device:output:buds")
    assert channels.selection == ("channel", "output")
    assert ui.app.editor.document.get(("channel", "output")) == {"type": "output", "device": "buds"}


def test_channels_are_added_duplicated_renamed_and_removed(ui: Ui):
    channels = page(ui)
    document = ui.app.editor.document
    channels.add("type:input")
    assert channels.selection == ("channel", "input")
    channels.add("type:input")
    assert channels.selection == ("channel", "input_2")
    # a copy of input_2 is input_3
    ui.click("entry_duplicate")
    assert channels.selection == ("channel", "input_3")

    # a new id: only one that can be one
    for bad in ("Mic", "out", "auto", "pool 1", ""):
        assert channels.rename(bad) is False
        assert channels.selection == ("channel", "input_3")
        assert "can't be the id" in channels.idProblem
    assert ui.item("channel_id").property("problem") is True
    assert ui.item("channel_id").property("text") == "input_3"
    assert channels.rename("mic") is True
    assert channels.selection == ("channel", "mic")
    assert channels.idProblem == ""
    assert list(document.get(("channel",))) == ["out", "browser", "input", "input_2", "mic"]
    assert '[channel.mic]\ntype = "input"' in document.render()
    # the same id again changes nothing
    assert channels.rename("mic") is True

    ui.click("entry_remove")
    assert "mic" not in document.get(("channel",))
    assert channels.selection == ("pool", "apps")
    ui.app.editor.undo()
    assert "mic" in document.get(("channel",))


def test_a_pool_is_added_renamed_and_removed(app: App):
    channels = backend(app)
    channels.add("pool:")
    assert channels.selection == ("pool", "pool")
    assert channels.inspector["title"] == "Pool of channels"
    channels.add("pool:apps")
    assert (channels.selection, channels.inspector["title"]) == (("pool", "pool_2"), "Pool of applications")
    channels.add("pool:people")
    assert channels.inspector["title"] == "Pool of people"
    assert channels.rename("friends")
    assert channels.selection == ("pool", "friends")
    assert [row["name"] for row in entries(channels)][-2:] == ["pool_2", "friends"]
    # taken by a channel or a pool
    assert not channels.rename("pool_2")
    channels.remove()
    assert channels.selection == ("pool", "apps")


def test_the_edit_menu_works_while_the_list_has_the_focus(ui: Ui):
    channels = page(ui)
    assert channels.editable == []
    ui.focus("channel_list")
    assert channels.editable == ["cut", "copy", "paste", "duplicate", "remove", "rename"]
    ui.click("entry_pool:apps")
    ui.focus("channel_list")
    # a built-in pool can only take a paste
    assert channels.editable == ["paste"]
    ui.focus("channel_id") if ui.item("channel_id").isVisible() else ui.focus("entry_add")
    assert channels.editable == []


def test_copy_cut_paste_and_duplicate_take_tables_as_text(app: App):
    channels = backend(app)
    document = app.editor.document
    channels.edit("copy")
    assert clipboard().startswith('[channel.out]\ntype = "output"')
    channels.edit("paste")
    assert channels.selection == ("channel", "out_2")
    channels.edit("duplicate")
    assert channels.selection == ("channel", "out_3")
    channels.edit("cut")
    assert "out_3" not in document.get(("channel",))
    assert "[channel.out_3]" in clipboard()
    channels.edit("paste")
    assert channels.selection == ("channel", "out_3")
    channels.edit("remove")
    assert "out_3" not in document.get(("channel",))
    # a text that is no table adds nothing
    QGuiApplication.clipboard().setText("not toml [")  # pyright: ignore[reportOptionalMemberAccess]
    channels.edit("paste")
    assert list(document.get(("channel",))) == ["out", "browser", "out_2"]


def test_another_channel_of_the_same_type_changes_the_form_in_place(app: App):
    channels = backend(app)
    channels.add("type:output")
    assert channels.selection == ("channel", "output")
    assert list(channels.forms.forms) == ["output"]
    form = channels.forms.forms["output"]
    assert form.base == ("channel", "output")
    assert rows(form)["color"]["info"]["set"] is False
    channels.pick("channel:out")
    assert form.base == ("channel", "out")
    assert rows(form)["color"]["info"]["value"] == "cyan"


def test_a_problem_marks_its_entry_and_shows_in_its_form(app: App):
    channels = backend(app)
    document = app.editor.document
    document.set(("channel", "out", "max_volume"), 500)
    app.editor.edited()
    assert entries(channels)[0]["problem"] is True
    assert entries(channels)[1]["problem"] is False
    assert " ".join(rows(channels.forms.forms["output"])["max_volume"]["info"]["problems"]).startswith(
        "Input should be less than"
    )


def test_a_problem_leads_to_its_place(ui: Ui):
    channels = page(ui)
    document = ui.app.editor.document
    document.set(("channel", "browser", "max_volume"), 500)
    ui.app.editor.edited()
    channels.reveal(["channel", "browser", "max_volume"])
    ui.settle()
    assert channels.selection == ("channel", "browser")
    ui.wait_until(lambda: bool(ui.items("row_max_volume")))
    # a pool, with a problem of one of its options
    channels.reveal(["pool", "apps", "hold"])
    assert channels.selection == ("pool", "apps")
    channels.reveal(["pool", "auto"])
    assert channels.selection == ("pool", "auto")
    channels.reveal(["channel", "nothing"])
    assert channels.selection == ("pool", "auto")
    channels.reveal(["state", "call"])
    channels.reveal([])
    assert channels.selection == ("pool", "auto")


def test_edits_are_undone_and_redone(app: App):
    channels = backend(app)
    form = channels.formOf("output")
    form.setValue("label", "Boxes")
    assert entries(channels)[0]["title"] == "Boxes  ·  out"
    app.editor.undo()
    assert entries(channels)[0]["title"] == "Speaker  ·  out"
    assert rows(form)["label"]["info"]["value"] == "Speaker"
    app.editor.redo()
    assert entries(channels)[0]["title"] == "Boxes  ·  out"


def test_a_revert_can_be_undone(app: App):
    channels = backend(app)
    app.editor.document.unset(("channel", "browser"))
    app.editor.edited()
    assert [row["name"] for row in entries(channels)][:2] == ["out", "apps"]
    app.editor.revert()
    assert [row["name"] for row in entries(channels)][:2] == ["out", "browser"]
    app.editor.undo()
    assert "browser" not in app.editor.document.get(("channel",))


def test_the_channels_with_sound_move_in_the_list(ui: Ui):
    from xtouch_daemon.gui.quick.pages.sound import sounding
    from xtouch_daemon.live.messages import Snapshot

    channels = page(ui)
    assert (entries(channels)[0]["sound"], entries(channels)[0]["soundKind"]) == ("out", "bars")
    assert entries(channels)[1]["soundKind"] == "bars"
    channels.add("type:homeassistant")
    assert entries(channels)[-5]["soundKind"] == ""
    snapshot = Snapshot("x", True, sound_server=True, mqtt=None, strips=(), sounding=("out",))
    channels.show_live(snapshot)
    assert sounding().sounds("out")
    badges = [item for item in ui.items("sound") if item.property("channel") == "out"]
    assert badges
    assert badges[0].property("active") is True
    channels.show_live(None)
    assert not sounding().sounds("out")


def test_the_show_functions_open_a_channel_or_a_pool(app: App):
    channels = backend(app)
    channels.show_channel("browser")
    assert channels.selection == ("channel", "browser")
    channels.show_channel("nope")
    assert channels.selection == ("channel", "browser")
    channels.show_pool("people")
    assert channels.selection == ("pool", "people")
    channels.show_pool("nope")
    assert channels.selection == ("pool", "people")


def test_the_form_shown_is_the_one_of_the_entry_picked(ui: Ui):
    channels = page(ui)
    ui.click("entry_channel:out")
    assert channels.shownForm is channels.formOf(channels.inspector["formKey"])
    assert channels.canEdit is True
    ui.click("entry_pool:people")
    assert channels.shownForm is channels.formOf(channels.inspector["formKey"])
    assert channels.canEdit is False


def test_a_preview_draws_its_steps_after_a_channel_of_another_type_was_open(ui: Ui):
    # the forms of each type of channel share the models of the previews: each drawing of one paints its steps
    ui.app.showPage("channels")
    ui.window.resize(1400, 3000)
    for key in ("channel:out", "channel:browser", "channel:out"):
        ui.app.channels.pick(key)  # pyright: ignore[reportAttributeAccessIssue]
        ui.settle()
        ui.grab()
    drawing = next(d for d in ui.items("partDrawing") if d.isVisible() and d.property("model").part == "fader")
    step = next(n for n in ui.items("partNext") if n.isVisible() and drawing.parentItem().isAncestorOf(n))
    corner = drawing.mapToScene(QPointF(0, 0))
    area = QRect(int(corner.x()), int(corner.y()), int(drawing.width()), int(drawing.height()))
    before = ui.grab().copy(area)
    ui.click(step)
    assert ui.grab().copy(area) != before
