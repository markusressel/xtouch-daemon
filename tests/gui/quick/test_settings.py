"""The page Settings: its sections, the fields of Behavior, absent sections and the aliases."""

from PyQt6.QtCore import QPointF
from PyQt6.QtQuick import QQuickItem

from tests.gui.quick.forms_host import alias_rows, settings
from tests.support.quick import Ui
from xtouch_daemon.gui.quick.pages.settings import SETTINGS_NAV
from xtouch_daemon.hardware import protocol


def show(ui: Ui, name: str) -> None:
    settings(ui).showSection(name)
    ui.settle()


def test_the_page_lists_its_sections(ui: Ui):
    show(ui, "behavior")
    assert [entry["name"] for entry in settings(ui).entries] == list(SETTINGS_NAV)
    assert ui.shows("settings_page_behavior")
    assert ui.shows("settings_nav_aliases")


def test_a_page_shows_every_section_of_its_entry(ui: Ui):
    # the four profiles of the loudness, one below the other: not only the first two
    show(ui, "loudness")
    for profile in ("music", "movies", "speech", "night"):
        assert ui.find(f"section_loudness.{profile}") is not None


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


def test_the_sections_of_loudness_share_a_page_and_write_their_own_tables(ui: Ui):
    show(ui, "loudness.movies")
    assert ui.shows("settings_page_loudness")
    settings(ui).reveal(["loudness", "movies", "max_lift"])
    ui.settle()
    # music above it: the form of a section with defaults shows without its table in the file
    movies = ui.items("field_max_lift")[1]
    ui.focus(movies)
    movies.setProperty("text", "")
    ui.type("12")
    assert ui.app.editor.document.get(("loudness", "movies", "max_lift")) == 12
    assert not ui.app.editor.document.has_section("loudness.music")


def test_names_and_numbers_are_rows_of_their_own(ui: Ui):
    # the decibels of each output: a row per name instead of a table typed as text
    show(ui, "boost")
    document = ui.app.editor.document
    ui.click("add_outputs")
    ui.wait_until(lambda: ui.find("mapping_name_outputs_0") is not None)
    assert document.get(("boost", "outputs")) is None
    ui.focus("mapping_name_outputs_0")
    ui.type("speakers")
    ui.focus("mapping_number_outputs_0")
    ui.item("mapping_number_outputs_0").setProperty("text", "")
    ui.type("6")
    assert document.get(("boost", "outputs")) == {"speakers": 6}

    ui.click("mapping_remove_outputs_0")
    assert document.get(("boost", "outputs")) is None


def test_a_choice_has_an_entry_that_leaves_it_out_of_the_file(ui: Ui):
    # not set: the entry "default: dips" is chosen; "fall" and back to it is no change of the file
    show(ui, "behavior")
    document = ui.app.editor.document
    settings(ui).reveal(["behavior", "meter_smoothing"])
    ui.settle()
    combo = ui.item("choice_meter_smoothing")
    assert combo.property("displayText") == "default: dips"

    def pick(item: str) -> None:
        ui.click("choice_meter_smoothing")
        ui.wait_until(lambda: ui.shows(item))
        ui.click(item)
        ui.settle()

    pick("choice_item_fall")
    assert document.get(("behavior", "meter_smoothing")) == "fall"
    pick("choice_item_unset")
    assert document.get(("behavior", "meter_smoothing")) is None
    assert not document.modified
    # "dips" itself is written: it stays when a new version changes the default
    pick("choice_item_dips")
    assert document.get(("behavior", "meter_smoothing")) == "dips"
    ui.settle()
    assert combo.property("displayText") == "dips"


def test_an_unset_switch_says_so(ui: Ui):
    show(ui, "behavior")
    settings(ui).reveal(["behavior", "meters"])
    ui.settle()
    assert ui.shows("switch_unset_meters")
    ui.click("switch_meters")
    assert not ui.shows("switch_unset_meters")
