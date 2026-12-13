"""
Parts bound to entities of Home Assistant in the forms: suggestions of what Home Assistant has (read with a fake, never
over the network), the options of a table of an entity, and the page of `[homeassistant]` with its test.
"""

from typing import Any

import pytest
from pytestqt.qtbot import QtBot

from tests.gui.quick.conftest import MakeApp, MakeUi
from tests.gui.quick.forms_host import settings
from tests.support.quick import Ui
from xtouch_daemon.config.sections import HomeAssistantConfig
from xtouch_daemon.gui.quick.app import App
from xtouch_daemon.gui.quick.forms import entity_table
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.forms.strips import channel_form
from xtouch_daemon.homeassistant.client import Fetched, HomeAssistantError
from xtouch_daemon.homeassistant.states import EntityState

SECTION = {"url": "http://ha.test:8123", "token": "the-token"}
ENTITIES = (
    EntityState("light.desk", "on", {"friendly_name": "Desk lamp", "brightness": 180}),
    EntityState("light.kitchen", "off", {"friendly_name": "Kitchen"}),
    EntityState("number.amp", "30", {"friendly_name": "Amp", "min": 10, "max": 60}),
    EntityState("sensor.temp", "21.5", {"friendly_name": "Temperature", "unit_of_measurement": "°C"}),
)


class FakeHome:
    """Home Assistant as the window reads it: its entities, or an error; the settings it was read with."""

    def __init__(self) -> None:
        self.error: str | None = None
        self.reads: list[HomeAssistantConfig] = []

    async def read(self, config: HomeAssistantConfig) -> Fetched:
        self.reads.append(config)
        if self.error is not None:
            raise HomeAssistantError(self.error)
        return Fetched("2026.11.0", ENTITIES)


@pytest.fixture
def home() -> FakeHome:
    return FakeHome()


def with_home_assistant(app: App) -> None:
    app.editor.add_section("homeassistant")
    for key, value in SECTION.items():
        app.editor.document.set(("homeassistant", key), value)
    app.editor.edited()


@pytest.fixture
def app(make_app: MakeApp, home: FakeHome) -> App:
    result = make_app(read_entities=home.read)
    with_home_assistant(result)
    return result


@pytest.fixture
def ui(make_ui: MakeUi, home: FakeHome) -> Ui:
    ui = make_ui(read_entities=home.read)
    with_home_assistant(ui.app)
    return ui


@pytest.fixture
def form(app: App) -> Form:
    result = channel_form(forms_of(app), "output")
    result.retarget(("channel", "out"))
    result.active = True
    return result


def suggested(form: Form, key: str, line: dict[str, Any] | None = None, text: str = "") -> dict[str, Any]:
    return form.suggestions(key, line or {}, text, "dark")


def test_the_entities_are_suggested_once_home_assistant_is_read(qtbot: QtBot, app: App, form: Form, home: FakeHome):
    forms_of(app).wantEntities()
    qtbot.waitUntil(lambda: len(suggested(form, "@entity")["rows"]) == len(ENTITIES))
    values = [row["value"] for row in suggested(form, "@entity")["rows"]]
    assert values == [entity.entity_id for entity in ENTITIES]
    assert [config.url for config in home.reads] == [SECTION["url"]]
    assert [row["value"] for row in suggested(form, "@entity", text="kitchen")["rows"]] == ["light.kitchen"]


def test_without_a_connection_the_list_says_why(qtbot: QtBot, app: App, form: Form, home: FakeHome):
    home.error = "can't connect to ws://ha.test: Connection refused"
    forms_of(app).wantEntities()
    qtbot.waitUntil(lambda: "Nothing answers" in forms_of(app).entityHint())
    result = suggested(form, "@entity")
    assert result["rows"] == []
    assert "check the address" in result["empty"]


def test_the_attributes_of_an_entity_are_suggested(qtbot: QtBot, app: App, form: Form):
    forms_of(app).wantEntities()
    qtbot.waitUntil(lambda: len(suggested(form, "@entity")["rows"]) > 0)
    assert suggested(form, "@attribute", {})["empty"] == "Pick the entity first"
    values = [row["value"] for row in suggested(form, "@attribute", {"entity": "light.desk"})["rows"]]
    assert "brightness" in values
    assert "unknown" in suggested(form, "@attribute", {"entity": "light.nowhere"})["empty"].lower()


def test_an_unset_number_takes_its_range_from_the_entity(qtbot: QtBot, app: App, form: Form):
    forms_of(app).wantEntities()
    qtbot.waitUntil(lambda: len(suggested(form, "@entity")["rows"]) > 0)
    table = {"entity": "number.amp", "service": "number.set_value"}
    assert form.entityStart("encoder", True, {**table, "min": 20, "max": 40}) == 20
    assert form.entityPlaceholder("entity", None, "entity", False, {}) == "e.g. light.desk"
    assert form.entityPlaceholder("entity", None, "service", False, {}) == "default: none"


# -- the page of [homeassistant] ------------------------------------------------------------------------------------


def test_the_settings_of_home_assistant_can_be_tried(ui: Ui, home: FakeHome):
    settings(ui).showSection("homeassistant")
    ui.settle()
    assert ui.shows("test_homeassistant")
    ui.click("test_homeassistant")
    ui.wait_until(lambda: bool(ui.text("test_result_homeassistant")))
    assert [config.url for config in home.reads][-1] == SECTION["url"]


def test_an_option_of_a_table_is_put_and_removed():
    table = entity_table.put({"entity": "light.desk"}, "step", 5, "entity")
    assert table == {"entity": "light.desk", "step": 5}
    assert entity_table.put(table, "step", None, "entity") == {"entity": "light.desk"}
    assert entity_table.put(table, "entity", None, "entity")["entity"] == ""
