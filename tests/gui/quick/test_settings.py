"""The page Settings: its sections, the fields of Behavior, absent sections and the aliases."""

import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtQuick import QQuickItem

from tests.gui.quick.conftest import MakeUi
from tests.gui.quick.forms_host import alias_rows, aliases, settings
from tests.support.quick import Ui
from xtouch_daemon.gui.domain.sequences import HOLD, duration
from xtouch_daemon.gui.domain.tokens import Motion
from xtouch_daemon.gui.quick.engine import building_of
from xtouch_daemon.gui.quick.pages.settings import SETTINGS_NAV, sequence_group
from xtouch_daemon.hardware import protocol


def show(ui: Ui, name: str) -> None:
    settings(ui).showSection(name)
    ui.settle()


def test_the_page_lists_its_sections(ui: Ui):
    show(ui, "behavior")
    assert [entry["name"] for entry in settings(ui).entries] == list(SETTINGS_NAV)
    assert ui.shows("settings_page_behavior")
    assert ui.shows("settings_nav_aliases")


def test_another_section_replaces_the_page(ui: Ui):
    show(ui, "behavior")
    ui.click("settings_nav_aliases")
    assert settings(ui).current == "aliases"
    assert ui.shows("settings_page_aliases")
    assert not ui.shows("settings_page_behavior")


def test_a_number_is_written_to_the_document(ui: Ui):
    show(ui, "behavior")
    ui.focus("field_encoder_step")
    ui.item("field_encoder_step").setProperty("text", "")
    ui.type("3")
    assert ui.app.editor.document.get(("behavior", "encoder_step")) == 3


def test_typing_into_one_option_is_one_undo_step(ui: Ui):
    show(ui, "behavior")
    ui.focus("field_max_volume")
    ui.item("field_max_volume").setProperty("text", "")
    ui.type("110")
    assert ui.app.editor.document.get(("behavior", "max_volume")) == 110
    ui.app.editor.undo()
    assert ui.app.editor.document.get(("behavior", "max_volume")) == 120


def test_a_switch_can_be_reset_to_its_default(ui: Ui):
    show(ui, "behavior")
    document = ui.app.editor.document
    settings(ui).reveal(["behavior", "meters"])
    ui.settle()
    ui.click("switch_meters")
    assert document.get(("behavior", "meters")) is False
    ui.click("reset_meters")
    assert document.get(("behavior", "meters")) is None
    assert ui.item("switch_meters").property("checked") is True


def test_the_help_shows_the_default_and_a_link(ui: Ui):
    show(ui, "behavior")
    text = ui.text("help_max_volume")
    assert "DEFAULT" in text
    assert "Learn&nbsp;more" in text


def test_a_value_changed_elsewhere_changes_its_row_in_place(ui: Ui):
    show(ui, "behavior")
    before = ui.item("field_encoder_step")
    ui.app.editor.document.set(("behavior", "encoder_step"), 4)
    ui.app.editor.edited()
    ui.settle()
    assert ui.item("field_encoder_step") is before
    assert ui.text("field_encoder_step") == "4"


def test_an_absent_section_is_added_and_removed(ui: Ui):
    show(ui, "homeassistant")
    document = ui.app.editor.document
    assert ui.shows("add_mqtt")
    ui.click("add_mqtt")
    assert document.has_section("mqtt")
    assert ui.shows("remove_mqtt")
    ui.click("remove_mqtt")
    assert not document.has_section("mqtt")
    assert ui.shows("add_mqtt")


def test_reveal_shows_the_section_of_an_option(ui: Ui):
    settings(ui).reveal(["behavior", "meters"])
    ui.settle()
    assert ui.app.page == "settings"
    assert settings(ui).current == "behavior"


def test_reveal_ignores_unknown_sections(ui: Ui):
    settings(ui).reveal(["nonsense", "x"])
    settings(ui).reveal([])
    assert settings(ui).current == "behavior"


def test_an_alias_is_added_edited_and_removed(ui: Ui):
    show(ui, "aliases")
    ui.click("alias_add")
    key = alias_rows(ui).keys()[-1]
    ui.wait_until(lambda: ui.find(f"alias_name_{key}") is not None)
    ui.focus(f"alias_name_{key}")
    ui.type("Discord")
    ui.focus(f"alias_alias_{key}")
    ui.type("Chat")
    assert ui.app.editor.document.get(("aliases",)).get("Discord") == "Chat"
    ui.click(f"alias_remove_{key}")
    assert key not in alias_rows(ui).keys()  # noqa: SIM118
    assert "Discord" not in ui.app.editor.document.get(("aliases",))


def test_a_name_twice_is_marked(ui: Ui):
    show(ui, "aliases")
    backend = aliases(ui)
    first, second = backend.add(), backend.add()
    backend.setName(first, "Discord")
    backend.setName(second, "Discord")
    ui.settle()
    assert any(
        alias_rows(ui).data(alias_rows(ui).index(at), Qt.ItemDataRole.UserRole + 2)["nameProblem"]
        for at in range(alias_rows(ui).count)
    )
    assert backend.rest


def test_an_entry_of_the_navigation_says_its_kind_and_sections(ui: Ui):
    entries = {entry["name"]: entry for entry in settings(ui).entries}
    assert entries["aliases"]["kind"] == "aliases"
    assert entries["aliases"]["sections"] == []
    assert entries["mqtt"]["sections"] == ["mqtt", "homeassistant"]
    assert entries["voip"]["kind"] == "plugins"
    assert entries["behavior"]["kind"] == "section"


@pytest.mark.parametrize("section", ["behavior", "device"])
def test_a_page_that_opens_is_there_at_its_height_and_does_not_grow(
    make_ui: MakeUi, monkeypatch: pytest.MonkeyPatch, section: str
):
    # while a page builds and in the frames it first shows, its parts take their sizes at once (`Building.quiet`):
    # only what changes after that moves. `behavior` opens with the page, `device` after it.
    monkeypatch.setattr(Motion, "enabled", True)
    ui = make_ui()
    ui.app.showPage("settings")
    if section != "behavior":
        ui.settle()
        show(ui, section)
    ui.grab()
    ui.grab()
    page = ui.item("settings_page_" + section)

    def parts() -> list[QQuickItem]:
        return [
            item
            for item in ui.all_items()
            if (meta := item.metaObject()) is not None
            and (meta.className() or "").startswith("Reveal_")
            and item.property("shown")
            and item.isVisible()
            and page.isAncestorOf(item)
        ]

    # the first moment its parts show
    ui.wait_until(lambda: bool(parts()))
    inside = parts()
    for part in inside:
        content = part.property("contentItem")
        assert part.height() == content.height()
    assert not building_of(ui.engine).busy


def test_the_navigation_is_as_wide_as_its_widest_entry_whichever_is_picked(ui: Ui):
    show(ui, "behavior")
    nav = ui.item("settings_nav")
    widest = max(ui.item("settings_nav_" + name).implicitWidth() for name in SETTINGS_NAV)
    assert nav.width() == widest + 2 * 8
    show(ui, "voip")
    assert nav.width() == widest + 2 * 8


# -- the previews of the startup and shutdown sequences ------------------------------------------------------------


def sequence_previews(ui: Ui) -> list[QQuickItem]:
    ui.app.editor.document.set(("device", "startup"), "show")
    ui.app.editor.edited()
    ui.app.showPage("settings")
    ui.settle()
    show(ui, "device")
    ui.grab()
    return ui.items("sequencePreview")


def test_the_startup_and_the_shutdown_have_a_preview_above_their_options(ui: Ui):
    startup, shutdown = sequence_previews(ui)
    assert startup.property("model").startup
    assert not shutdown.property("model").startup
    assert startup.property("model").pace.sequence == "show"
    assert shutdown.property("model").pace.sequence == "sweep"
    assert len(ui.items("sequenceStrips")[0].childItems()) == protocol.STRIPS + 1  # the strips and the Repeater
    row = ui.item("row_startup")
    assert (
        startup.mapToItem(row, QPointF(0, 0)).y() + startup.height()
        <= ui.item("choice_startup").mapToItem(row, QPointF(0, 0)).y()
    )


def test_a_preview_plays_the_sequence_of_the_values_from_its_start(ui: Ui):
    startup, _ = sequence_previews(ui)
    model = startup.property("model")
    model.seek(0.5)
    ui.app.editor.document.set(("device", "startup_show_fader"), 90)
    ui.app.editor.edited()
    ui.settle()
    assert model.pace.fader == 0.9
    assert model.time == 0
    # a value that is wrong: it plays what it played
    ui.app.editor.document.set(("device", "startup_show_fader"), 900)
    ui.app.editor.edited()
    ui.settle()
    assert model.pace.fader == 0.9


def test_the_replay_button_plays_it_from_the_start(ui: Ui):
    startup, _ = sequence_previews(ui)
    model = startup.property("model")
    model.seek(0.5)
    ui.click(ui.items("sequenceReplay")[0])
    assert model.time == 0


def test_a_preview_plays_over_and_over_while_it_shows(monkeypatch: pytest.MonkeyPatch, ui: Ui):
    startup, _ = sequence_previews(ui)
    model = startup.property("model")
    assert not model.playing  # the motion is off in tests
    monkeypatch.setattr(Motion, "enabled", True)
    model.playing = True
    ui.wait_until(lambda: model.time > 0.05)
    # at the end and the pause after it, from the start again
    model.seek(duration(model.pace, True) + HOLD - 0.001)
    ui.wait_until(lambda: model.time < 0.5)
    assert model.strips[0].view.face.state.color in ("off", "white")
    ui.app.showPage("slots")
    ui.settle()
    assert not model.playing


def test_only_the_options_of_a_sequence_of_the_device_have_a_preview():
    assert sequence_group("device", "startup_show_step") == ("Startup sequence", "startup")
    assert sequence_group("device", "shutdown") == ("Shutdown sequence", "shutdown")
    assert sequence_group("device", "name") == ("", "")
    assert sequence_group("behavior", "startup") == ("", "")


def test_the_entries_of_the_navigation_and_the_options_have_icons(ui: Ui):
    sequence_previews(ui)  # the page Extender, with a section [device]
    assert ui.item("settings_nav_icon_device").property("name") == "tune-vertical"
    assert ui.item("settings_nav_icon_voip").isVisible()
    icon = ui.item("icon_virtual")
    assert icon.property("name") == "monitor"
    assert icon.isVisible()
    # the name starts after the icon
    title = ui.item("title_virtual")
    assert title.property("leftPadding") >= icon.width()
