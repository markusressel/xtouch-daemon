"""
The entities of Home Assistant in the GUI: suggestions, what an unset option does by the domain, the status of the
connection, the test of the settings, and the entities the window keeps.
"""

import dataclasses

import pytest
from pydantic import SecretStr

from tests.support.homeassistant import FakeHomeAssistant, hass_config
from xtouch_daemon.config.sections import HomeAssistantConfig
from xtouch_daemon.gui.domain.entities import (
    STALE_AFTER,
    EntityCache,
    Tried,
    data_text,
    entity_suggestion,
    explain,
    live_status,
    parse_data,
    section_config,
    try_home_assistant,
    value_placeholder,
    why_no_entities,
)
from xtouch_daemon.gui.domain.status import Status, Tone
from xtouch_daemon.homeassistant.client import Fetched, fetch
from xtouch_daemon.homeassistant.states import EntityState
from xtouch_daemon.live.messages import HomeAssistantState, Snapshot

LIGHT = EntityState("light.desk", "on", {"friendly_name": "Desk lamp", "brightness": 180})
NUMBER = EntityState("number.amp", "30", {"friendly_name": "Amp", "min": 10, "max": 60})
SENSOR = EntityState("sensor.temp", "21.5", {"unit_of_measurement": "°C"})
CONNECTED = HomeAssistantState("http://ha.test:8123", True, True, None, 120, 3, "2026.11.0")


def test_the_section_is_read_from_the_editor():
    assert section_config(None) is None
    config = section_config({"url": "http://ha.test:8123", "token": "t"})
    assert isinstance(config, HomeAssistantConfig)
    assert config.url == "http://ha.test:8123"
    assert section_config({"url": "http://ha.test:8123"}) == (
        "needs token, token_file or token_env: a long-lived access token of Home Assistant"
    )
    assert str(section_config({"token": "t"})).startswith("url: ")


def test_an_entity_is_suggested_with_its_name_and_state():
    assert entity_suggestion(LIGHT).value == "light.desk"
    assert entity_suggestion(LIGHT).detail == "Desk lamp"
    assert entity_suggestion(LIGHT).origin == "on"
    # without a name, its id only; a number with its unit
    assert entity_suggestion(SENSOR).detail == ""
    assert entity_suggestion(SENSOR).origin == "21.5 °C"
    gone = entity_suggestion(EntityState("switch.fan", "unavailable", {"unit_of_measurement": "W"}))
    assert gone.origin == "unavailable"
    assert not gone.present


@pytest.mark.parametrize(
    ("error", "short"),
    [
        ("Home Assistant refused the token (Invalid access token or password)", "bad token"),
        ("needs token, token_file or token_env: a long-lived access token of Home Assistant", "no token"),
        ("this is no WebSocket API of Home Assistant (it sent 'hello')", "no Home Assistant"),
        ("Home Assistant did not answer within 10 s", "no answer"),
        ("can't connect to ws://ha.test:8123/api/websocket: Connection refused", "unreachable"),
        ("something else", "error"),
    ],
)
def test_an_error_says_what_to_check(error: str, short: str):
    assert explain(error).short == short


def test_the_daemons_connection_shows():
    assert live_status(None).text == "unknown"
    snapshot = Snapshot("x", True, True, None, ())
    assert live_status(snapshot).text == "not in use"
    status = live_status(dataclasses.replace(snapshot, homeassistant=CONNECTED))
    assert status == Status(
        "connected",
        Tone.GOOD,
        "Connected to Home Assistant 2026.11.0 at http://ha.test:8123: 120 entities, 3 of them on the device.",
    )
    syncing = dataclasses.replace(CONNECTED, synced=False, version=None)
    assert live_status(dataclasses.replace(snapshot, homeassistant=syncing)).text == "syncing"
    connecting = dataclasses.replace(CONNECTED, connected=False, synced=False)
    assert live_status(dataclasses.replace(snapshot, homeassistant=connecting)).tone == Tone.WARN
    refused = dataclasses.replace(connecting, error="Home Assistant refused the token (Invalid)")
    status = live_status(dataclasses.replace(snapshot, homeassistant=refused))
    assert (status.text, status.tone) == ("bad token", Tone.BAD)
    # a refused token is not tried again
    assert "tries again" not in status.tip
    down = dataclasses.replace(connecting, error="can't connect to ws://ha.test:8123/api/websocket: refused")
    assert "tries again" in live_status(dataclasses.replace(snapshot, homeassistant=down)).tip


async def test_the_settings_are_tried_once():
    home = FakeHomeAssistant()
    home.set("light.desk", "on", friendly_name="Desk lamp")

    async def read(config: HomeAssistantConfig) -> Fetched:
        return await fetch(config, home.connect)

    tried = await try_home_assistant(hass_config(), read)
    assert tried.status == Status("Connected to Home Assistant 2026.11.0 at http://ha.test:8123: 1 entity.", Tone.GOOD)
    assert tried.entities is not None
    assert [entity.entity_id for entity in tried.entities] == ["light.desk"]

    refused = await try_home_assistant(hass_config(token="wrong"), read)
    assert refused.status.tone == Tone.BAD
    assert refused.status.tip.startswith("Home Assistant does not take the token.")
    assert refused.entities is None
    home.refuse = 1
    unreachable = await try_home_assistant(hass_config(), read)
    assert "Connection refused" in unreachable.status.text
    assert unreachable.status.tip.startswith("Nothing answers at `url`")
    assert unreachable.error is not None


def test_the_entities_are_read_again_for_other_settings_or_later():
    cache = EntityCache()
    config = hass_config()
    assert cache.wants(config, 0)
    cache.start(config)
    # one read at a time
    assert not cache.wants(config, 0)
    assert why_no_entities(config, cache, None) == "Reading the entities of Home Assistant…"
    assert cache.done(config, Tried(Status("ok", Tone.GOOD), (LIGHT,)), 10)
    assert cache.entity("light.desk") == LIGHT
    assert cache.entity(None) is None
    assert why_no_entities(config, cache, None) == ""
    assert not cache.wants(config, 10 + STALE_AFTER - 1)
    assert cache.wants(config, 10, again=True)
    assert cache.wants(config, 10 + STALE_AFTER)
    other = HomeAssistantConfig(url="http://other:8123", token=SecretStr("t"))
    assert cache.wants(other, 11)
    # the entities are of other settings
    assert why_no_entities(other, cache, None) == ""

    cache.done(config, Tried(Status("no", Tone.BAD), None, "can't connect to ws://x: Connection refused"), 20)
    assert cache.entities == ()
    assert why_no_entities(config, cache, None) == (
        "No suggestions: Nothing answers at `url`: check the address and that Home Assistant runs."
    )
    # the daemon reaches it
    assert why_no_entities(config, cache, CONNECTED).endswith(
        "The daemon is connected, with 120 entities: the window may lack the token it has."
    )
    cache.done(config, Tried(Status("x", Tone.BAD), None, "odd"), 30)
    assert why_no_entities(config, cache, None) == "No suggestions: odd"
    cache.done(config, Tried(Status("ok", Tone.GOOD), ()), 40)
    assert why_no_entities(config, cache, None) == "No suggestions: Home Assistant has no entities."


@pytest.mark.parametrize(
    ("name", "table", "entity", "expected"),
    [
        # the form reads the range of a fader from these: the first number is the value
        ("max", {"entity": "light.desk"}, LIGHT, "255, of a light"),
        ("min", {"entity": "number.amp"}, NUMBER, "10, the entity's min"),
        ("max", {"entity": "number.amp"}, None, "100, of a number"),
        ("max", {"entity": "light.desk", "attribute": "color_temp"}, LIGHT, "100"),
        ("min", {"entity": "switch.fan"}, None, "0"),
        ("attribute", {"entity": "light.desk"}, LIGHT, "brightness, of a light"),
        ("attribute", {"entity": "number.amp"}, NUMBER, "none: the state"),
        ("service", {"entity": "cover.blind"}, None, "cover.set_cover_position, of a cover"),
        ("service", {"entity": "switch.fan"}, None, "none: set one, nothing sets this of a switch by itself"),
        ("data", {"entity": "light.desk"}, LIGHT, '{ brightness = "{value}" }, of a light'),
        ("data", {"entity": "switch.fan"}, None, 'none, e.g. { value = "{value}" }'),
        ("min", {"entity": "not an id"}, None, "by its domain"),
        ("label", {"entity": "light.desk"}, LIGHT, None),
    ],
)
def test_an_unset_option_of_an_entity_says_what_its_domain_does(
    name: str, table: dict[str, str], entity: EntityState | None, expected: str | None
):
    assert value_placeholder(name, table, entity) == expected


def test_the_data_of_a_service_is_typed_as_an_inline_table():
    assert data_text({"brightness_pct": 50}) == "{brightness_pct = 50}"
    assert (data_text(None), data_text("x")) == ("", "x")
    assert parse_data(" { brightness_pct = 50 } ") == {"brightness_pct": 50}
    assert (parse_data("  "), parse_data("{ broken"), parse_data("5")) == (None, "{ broken", "5")
