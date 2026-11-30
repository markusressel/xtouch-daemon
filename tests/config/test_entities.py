"""
Bindings of entities of Home Assistant (`{ entity = "..." }`, `{ service = "..." }`) and the `[homeassistant]` section
they need, as the configuration takes them, and the problems it finds, named by their place.
"""

import pytest

from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.bindings import (
    EntityBinding,
    EntityLevelBinding,
    EntityValueBinding,
    ServiceAction,
)
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.config.strip import BaseStripConfig
from xtouch_daemon.config.strips import CustomStripConfig

HOME_ASSISTANT = '[homeassistant]\nurl = "http://homeassistant.local:8123"\ntoken = "abc"\n'

CHANNELS = """\
[channel.out]
type = "output"
device = "speakers"
meter = { entity = "sensor.cpu", min = 30, max = 90 }
color = { entity = "light.desk" }
lcd = { entity = "sensor.temperature" }
select = { press = { service = "light.toggle", entity = "light.desk" }, led = { entity = "light.desk" } }

[channel.lamp]
type = "custom"
label = "Lamp"
fader = { entity = "light.desk" }
encoder = { entity = "light.desk", attribute = "color_temp", service = "light.turn_on", data = { kelvin = "{value}" } }
present = { entity = "light.desk" }
mute = { press = { service = "script.party" } }

[slots]
1 = "out"
2 = "lamp"

[controls.3]
encoder = { entity = "media_player.tv" }
lcd = { entity = "media_player.tv", attribute = "media_title" }
rec = { service = "media_player.media_play_pause", entity = "media_player.tv" }
"""


def test_parts_show_and_set_entities() -> None:
    config = parse_config(HOME_ASSISTANT + CHANNELS)
    out = config.slots.channels["out"]
    assert isinstance(out, BaseStripConfig)
    assert out.meter == EntityLevelBinding(entity="sensor.cpu", min=30, max=90)
    assert out.color == EntityBinding(entity="light.desk")
    assert out.button("select").press == ServiceAction(service="light.toggle", entity="light.desk")
    assert out.button("select").led == EntityBinding(entity="light.desk")
    lamp = config.slots.channels["lamp"]
    assert isinstance(lamp, CustomStripConfig)
    assert lamp.fader == EntityValueBinding(entity="light.desk")
    assert lamp.valued
    assert not lamp.value_bound
    assert list(config.slots.entities) == [
        "channel.out.lcd",
        "channel.out.color",
        "channel.out.meter",
        "channel.out.select.press",
        "channel.out.select.led",
        "channel.lamp.fader",
        "channel.lamp.encoder",
        "channel.lamp.present",
        "channel.lamp.mute.press",
        "controls.3.encoder",
        "controls.3.lcd",
        "controls.3.rec.press",
    ]
    # the bindings with a service's data are hashable as the others
    press = out.button("select").press
    assert isinstance(lamp.encoder, EntityValueBinding)
    assert isinstance(press, ServiceAction)
    assert hash(lamp.encoder) == hash(lamp.encoder.model_copy())
    assert hash(press) == hash(ServiceAction(service="light.toggle", entity="light.desk"))
    assert hash(press) != hash(lamp.encoder)


def test_entities_need_the_section_where_they_are() -> None:
    with pytest.raises(ConfigError) as error:
        parse_config(CHANNELS)
    lines = str(error.value).splitlines()[1:]
    assert lines[:2] == [
        "  channel.out.lcd.entity: an entity of Home Assistant needs a [homeassistant] section",
        "  channel.out.color.entity: an entity of Home Assistant needs a [homeassistant] section",
    ]
    assert "  channel.out.select.press.service: an entity of Home Assistant needs a [homeassistant] section" in lines
    assert "  controls.3.rec.press.service: an entity of Home Assistant needs a [homeassistant] section" in lines
    assert len(lines) == 12


def custom(part: str) -> str:
    return HOME_ASSISTANT + f'[channel.c]\ntype = "custom"\nlabel = "C"\n{part}\n[slots]\n1 = "c"\n'


def test_an_audio_fader_bound_to_an_entity_gives_the_volume_to_the_encoder() -> None:
    text = (
        HOME_ASSISTANT + '[channel.o]\ntype = "output"\nfader = { entity = "light.x" }\nencoder = "balance"\n'
        '[slots]\n1 = "o"\n'
    )
    with pytest.raises(ConfigError, match="with the fader bound to an entity, the encoder sets the volume"):
        parse_config(text)
