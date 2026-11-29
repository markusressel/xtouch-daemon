import asyncio
import dataclasses
import json
from collections.abc import AsyncIterator

import pytest

from tests.support.audio import FakeBackend, output
from tests.support.commands import FakeCommands
from tests.support.hardware import RecordingSurface
from tests.support.mqtt import FakeBroker
from tests.support.slots import Rig
from tests.support.strips import build, strips_of
from tests.support.tasks import finish_tasks, settle
from tests.support.waiting import until
from xtouch_daemon import mqtt as mqtt_module
from xtouch_daemon.audio.meter import Lit
from xtouch_daemon.audio.model import AudioState, Direction
from xtouch_daemon.config.bindings import ValueBinding
from xtouch_daemon.config.buttons import ButtonSetup
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.config.sections import BehaviorConfig, MqttConfig
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Button, Color, Led, RingMode
from xtouch_daemon.mqtt import MqttBridge
from xtouch_daemon.strips import homeassistant as homeassistant_module
from xtouch_daemon.strips.base import Identity, Look, StripEnv, VolumeStrip
from xtouch_daemon.strips.bound import Parts
from xtouch_daemon.strips.homeassistant import EVENT_TYPES, HomeAssistantStrip, LatestValue, value_step

TOPIC = "homeassistant/{component}/xtouch/lights_{part}/{kind}"


def topic(component: str, part: str, kind: str = "state") -> str:
    return TOPIC.format(component=component, part=part, kind=kind)


@pytest.fixture
def broker() -> FakeBroker:
    return FakeBroker()


@pytest.fixture
def bridge(broker: FakeBroker, monkeypatch: pytest.MonkeyPatch) -> MqttBridge:
    monkeypatch.setattr(mqtt_module, "RECONNECT_DELAY", 0.001)
    monkeypatch.setattr(homeassistant_module, "FADER_PUBLISH_INTERVAL", 0.005)
    return MqttBridge(MqttConfig(host="broker"), client_factory=broker.client)


@pytest.fixture
async def strip(surface: RecordingSurface, bridge: MqttBridge) -> AsyncIterator[HomeAssistantStrip]:
    env = StripEnv(FakeBackend(), BehaviorConfig(encoder_step=5), bridge)
    controller = HomeAssistantStrip(
        surface.strips[0], env, bridge, Identity("lights", "Lights"), Look("Lights", "cyan")
    )
    yield controller
    controller.close()
    await finish_tasks()


async def connect(strip: HomeAssistantStrip, bridge: MqttBridge) -> None:
    bridge.on_connection = lambda connected: strip.show()
    await bridge.set_entities(strip.entities)
    bridge_task = asyncio.create_task(bridge.run())
    await until(lambda: bridge.ready and strip.fader.state is not None)
    assert not bridge_task.done()


def move(strip: HomeAssistantStrip, surface: RecordingSurface, fraction: float) -> None:
    """A hand moves the fader (the surface knows where it is then, the strip gets the event)."""
    surface.strips[0].moved_by_hand(protocol.fader_value(fraction))
    strip.on_fader(fraction)


def published(broker: FakeBroker, state_topic: str) -> list[str]:
    return [payload for t, payload, _ in broker.published if t == state_topic]


async def test_without_home_assistant_the_strip_shows_its_configuration_and_offline(
    strip: HomeAssistantStrip, surface: RecordingSurface
) -> None:
    strip.update(AudioState())

    s = surface.strips[0]
    assert s.text == ["Lights", "offline"]
    assert s.color == Color.CYAN
    assert all(s.leds[button] == Led.OFF for button in Button)


async def test_the_entities_start_with_the_configuration(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)

    assert broker.retained[topic("text", "top")] == "Lights"
    assert broker.retained[topic("select", "color")] == "cyan"
    assert broker.retained[topic("select", "mute_led")] == "off"
    assert surface.strips[0].text == ["Lights", ""]
    assert surface.strips[0].color == Color.CYAN
    discovery = json.loads(broker.retained[topic("text", "top", "config")])
    assert discovery["max"] == protocol.LCD_CELL_WIDTH
    assert discovery["name"] == "Lights top line"
    events = json.loads(broker.retained[topic("event", "buttons", "config")])
    assert events["event_types"] == EVENT_TYPES
    assert events["device_class"] == "button"


async def test_home_assistant_drives_the_strip(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)

    broker.publish(topic("number", "fader", "set"), "75")
    broker.publish(topic("number", "encoder", "set"), "100")
    broker.publish(topic("text", "top", "set"), "Desk")
    broker.publish(topic("text", "bottom", "set"), "80%")
    broker.publish(topic("select", "color", "set"), "red")
    broker.publish(topic("select", "mute_led", "set"), "on")
    broker.publish(topic("select", "rec_led", "set"), "flash")
    await until(lambda: surface.strips[0].leds.get(Button.REC) == Led.FLASH)
    await surface.settled()

    s = surface.strips[0]
    assert surface.faders(0)[-1] == protocol.fader_value(0.75)
    assert s.ring == (protocol.RING_MAX, RingMode.WRAP)
    assert s.text == ["Desk", "80%"]
    assert s.color == Color.RED
    assert s.leds[Button.MUTE] == Led.ON
    assert s.leds[Button.SELECT] == Led.OFF


async def test_home_assistant_sets_a_meter_that_holds(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker
) -> None:
    # without a connection the meter shows nothing
    assert strip.held_meter("pre_fader") is None
    await connect(strip, bridge)
    assert broker.retained[topic("number", "meter")] == "0"
    discovery = json.loads(broker.retained[topic("number", "meter", "config")])
    assert (discovery["min"], discovery["max"], discovery["step"]) == (0, 100, 1)
    assert strip.held_meter("pre_fader") == Lit(0)

    # 0..100 % over the levels of the meter
    for percent, level in (("50", 7), ("100", protocol.METER_MAX), ("3", 0), ("4", 1), ("150", protocol.METER_MAX)):
        broker.publish(topic("number", "meter", "set"), percent)
        await until(lambda percent=percent: strip.meter_level.target_state == percent)
        assert strip.held_meter("pre_fader") == Lit(level), percent


async def test_a_color_that_is_no_color_shows_the_configured_one(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    broker.retained[topic("select", "color")] = "pink"

    await connect(strip, bridge)

    assert surface.strips[0].color == Color.CYAN


async def test_the_fader_publishes_while_it_moves_and_stays_where_it_was_let_go(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)
    await surface.settled()
    surface.sent.clear()

    strip.on_touch(True)
    surface.strips[0].touch(True)
    move(strip, surface, 0.1)
    await until(lambda: strip.fader.state == "10")
    # moves while it waits to publish again: only the newest one goes out
    for fraction in (0.2, 0.3, 0.4, 0.5):
        move(strip, surface, fraction)
    strip.on_touch(False)
    surface.strips[0].touch(False)
    await until(lambda: strip.fader.state == "50")
    await surface.settled()

    values = published(broker, topic("number", "fader"))
    # not every step: the first, then the newest
    assert values == ["0", "10", "50"]
    # the motor did not move it back to an older value on its way: it only gets where it was let go (or the device
    # would move it back to the value it got before the touch)
    assert set(surface.faders(0)) == {protocol.fader_value(0.5)}
    events = [json.loads(p)["event_type"] for p in published(broker, topic("event", "buttons"))]
    assert events == ["fader_touched", "fader_released"]


async def test_a_release_without_move_keeps_the_fader(
    strip: HomeAssistantStrip, bridge: MqttBridge, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)
    await surface.settled()
    surface.sent.clear()

    strip.on_touch(True)
    strip.on_touch(False)
    await surface.settled()

    assert surface.faders(0) == []


async def test_the_encoder_sets_its_number_in_steps(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)

    strip.on_encoder(3)
    strip.on_encoder(-1)
    assert surface.strips[0].ring == (round(0.1 * (protocol.RING_MAX - 1)) + 1, RingMode.WRAP)
    await until(lambda: strip.encoder.state == "10")
    strip.on_encoder(-10)
    await until(lambda: strip.encoder.state == "0")
    strip.on_encoder(100)
    await until(lambda: strip.encoder.state == "100")

    assert published(broker, topic("number", "encoder"))[-1] == "100"


async def test_buttons_and_the_encoder_send_events(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)

    strip.on_button(Button.MUTE, True)
    strip.on_button(Button.MUTE, False)
    strip.on_encoder_press(True)
    strip.on_encoder_press(False)
    events_topic = topic("event", "buttons")
    await until(lambda: len(published(broker, events_topic)) == 4)

    events = [json.loads(payload)["event_type"] for payload in published(broker, events_topic)]
    assert events == ["mute_pressed", "mute_released", "encoder_pressed", "encoder_released"]
    # a press does not switch the LED: that is up to Home Assistant
    assert surface.strips[0].leds[Button.MUTE] == Led.OFF


async def test_without_home_assistant_the_device_does_nothing(strip: HomeAssistantStrip, broker: FakeBroker) -> None:
    strip.on_fader(0.5)
    strip.on_encoder(2)
    strip.on_button(Button.SOLO, True)
    strip.on_touch(True)
    await asyncio.sleep(0.01)

    assert broker.published == []


async def test_a_strip_shows_offline_when_the_broker_is_gone(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)
    broker.publish(topic("text", "bottom", "set"), "on")
    await until(lambda: surface.strips[0].text[1] == "on")

    broker.refuse = 1000
    broker.disconnect()
    await until(lambda: surface.strips[0].text[1] == "offline")


async def test_a_closed_strip_no_longer_follows_home_assistant(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)

    strip.close()
    broker.publish(topic("text", "top", "set"), "Other")
    await until(lambda: strip.top.state == "Other")

    assert surface.strips[0].text[0] == "Lights"


async def test_a_strip_without_label_is_named_by_its_position(surface: RecordingSurface, bridge: MqttBridge) -> None:
    env = StripEnv(FakeBackend(), BehaviorConfig(), bridge)
    (config,) = strips_of("".join(f'[channel.{name}]\ntype = "homeassistant"\n' for name in "abc"))[2:]
    strip = build(config, surface.strips[2], env)
    assert isinstance(strip, HomeAssistantStrip)

    assert strip.fader.name == "Strip 3 fader"
    assert strip.title == "Strip 3"
    assert strip.fader.entity_id == "number.xtouch_strip_3_fader"
    assert strip.entities[strip.top] == ""
    assert strip.entities[strip.lcd_color] == "white"
    strip.close()


async def test_another_look_is_what_shows_while_not_connected(surface: RecordingSurface, bridge: MqttBridge) -> None:
    env = StripEnv(FakeBackend(), BehaviorConfig(), bridge)
    strip = HomeAssistantStrip(surface.strips[0], env, bridge, Identity("lights", "Lights"), Look("Lights"))
    strip.set_look(Look("Lamps", "red"))
    strip.update(AudioState())
    assert surface.strips[0].text[0] == "Lamps"
    assert strip.default_color == "red"
    strip.close()


class GatedNumber:
    """A number entity whose publishing waits for `gate`."""

    def __init__(self) -> None:
        self.target_state: str | None = "0"
        self.entity_id = "number.gated"
        self.gate = asyncio.Event()
        self.published: list[float] = []

    async def set_state(self, value: float) -> None:
        await self.gate.wait()
        self.published.append(value)
        self.target_state = str(value)


async def test_a_value_set_while_the_last_one_is_published_goes_out_after_it() -> None:
    entity = GatedNumber()
    latest = LatestValue(entity, 0)  # type: ignore[arg-type]

    latest.set(10)
    await asyncio.sleep(0)
    latest.set(20)
    latest.set(30)
    assert latest.value == 30
    entity.gate.set()
    await until(lambda: latest.wanted is None)

    assert entity.published == [10, 30]
    assert latest.value == 30
    latest.cancel()


async def test_a_new_configuration_waits_for_the_states_of_its_entities(
    strip: HomeAssistantStrip, bridge: MqttBridge, broker: FakeBroker, surface: RecordingSurface
) -> None:
    await connect(strip, bridge)
    env = StripEnv(FakeBackend(), BehaviorConfig(), bridge)
    new = HomeAssistantStrip(surface.strips[1], env, bridge, Identity("other", "Other"), Look("Other"))

    new.update(AudioState())
    new.on_encoder(1)

    assert surface.strips[1].text == ["Other", "offline"]
    new.close()


# -- the fader or the encoder of an audio strip in Home Assistant ----------------------------------------------------

SPEAKER = AudioState(outputs=(output("speaker", 50),))


def audio_strip(surface: RecordingSurface, bridge: MqttBridge, config: str) -> VolumeStrip:
    """The strip of the channel `lights`."""
    env = StripEnv(FakeBackend(), BehaviorConfig(encoder_step=5), bridge)
    (strip_config,) = strips_of(config)
    controller = build(strip_config, surface.strips[0], env, {}, "lights")
    assert isinstance(controller, VolumeStrip)
    return controller


async def connect_audio(strip: VolumeStrip, bridge: MqttBridge) -> None:
    bridge.on_connection = lambda connected: strip.show()
    await bridge.set_entities(strip.entities)
    running.append(asyncio.create_task(bridge.run()))
    await until(lambda: strip.controls is not None and strip.controls.connected)


MQTT = '[mqtt]\nhost = "broker"\n'
running: list[asyncio.Task[None]] = []


async def test_the_encoder_of_an_audio_strip_is_a_number_of_home_assistant(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    strip = audio_strip(surface, bridge, '[channel.l]\ntype = "output"\ndevice = "speaker"\nencoder = "homeassistant"')
    strip.update(SPEAKER)
    # not there yet: the encoder does nothing
    strip.on_encoder(1)
    strip.on_encoder_press(True)
    assert surface.strips[0].ring == (0, RingMode.DOT)

    await connect_audio(strip, bridge)
    events = json.loads(broker.retained[topic("event", "buttons", "config")])
    assert events["event_types"] == ["encoder_pressed", "encoder_released"]
    assert set(json.loads(broker.retained[topic("number", "encoder", "config")])) >= {"min", "max"}

    broker.publish(topic("number", "encoder", "set"), "50")
    await until(lambda: surface.strips[0].ring == (6, RingMode.WRAP))
    strip.on_encoder(2)
    await until(lambda: published(broker, topic("number", "encoder"))[-1:] == ["60"])
    assert surface.strips[0].text[1] == "60%"
    strip.on_encoder_press(True)
    await until(lambda: len(published(broker, topic("event", "buttons"))) == 1)
    assert json.loads(published(broker, topic("event", "buttons"))[0])["event_type"] == "encoder_pressed"

    # also while the device is gone; the fader still sets the volume
    strip.update(AudioState())
    assert surface.strips[0].ring == (7, RingMode.WRAP)
    strip.on_encoder(-2)
    await until(lambda: published(broker, topic("number", "encoder"))[-1:] == ["50"])
    assert strip.entities == strip.controls.entities  # type: ignore[union-attr]
    strip.close()
    await finish_tasks()


async def test_with_the_fader_in_home_assistant_the_encoder_sets_the_volume(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    strip = audio_strip(surface, bridge, '[channel.l]\ntype = "output"\ndevice = "speaker"\nfader = "homeassistant"\n')
    backend = strip.env.backend
    assert isinstance(backend, FakeBackend)
    strip.update(SPEAKER)
    # not there yet: the fader does nothing, and stays where it is
    strip.on_fader(0.3)
    assert surface.faders(0) == []

    await connect_audio(strip, bridge)
    broker.publish(topic("number", "fader", "set"), "80")
    await until(lambda: surface.strips[0].fader == protocol.fader_value(0.8))

    strip.on_touch(True)
    move(strip, surface, 0.25)  # type: ignore[arg-type]
    strip.on_touch(False)
    await until(lambda: published(broker, topic("number", "fader"))[-1:] == ["25"])
    await until(lambda: len(published(broker, topic("event", "buttons"))) == 2)

    # the encoder: the volume, without moving the fader
    strip.on_encoder(2)
    await settle()
    strip.on_encoder_press(True)
    await settle()
    assert [call[3] for call in backend.calls] == [60, 100]
    # an idle strip leaves the fader to Home Assistant
    strip.update(AudioState())
    assert surface.strips[0].fader == protocol.fader_value(0.25)
    strip.close()
    await finish_tasks()


CHOICES_CONFIG = """
[mqtt]
host = "broker"

[channel.out]
type = "output"
choices = [{ label = "Phones", device = "phones" }, { label = "Speaker", device = "speaker" }, { device = "buds" }]
"""


async def test_the_choice_of_a_strip_is_a_select_in_home_assistant(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    (config,) = strips_of(CHOICES_CONFIG)
    backend = FakeBackend()
    controller = build(config, surface.strips[0], StripEnv(backend, BehaviorConfig(), bridge), {}, "out")
    state = AudioState(outputs=(output("phones"), output("speaker")), default_output="phones")
    controller.update(state)
    await bridge.set_entities(controller.entities)
    task = asyncio.create_task(bridge.run())
    select = "homeassistant/select/xtouch/out_output"
    await until(lambda: bridge.ready)
    discovery = json.loads(broker.retained[f"{select}/config"])
    assert discovery["options"] == ["Phones", "Speaker", "buds"]
    assert discovery["name"] == "Strip 1 output"
    await until(lambda: broker.retained.get(f"{select}/state") == "Phones")

    # chosen in Home Assistant: like Select
    broker.publish(f"{select}/set", "Speaker")
    await until(lambda: ("set_default", Direction.OUTPUT, "speaker") in backend.calls)
    assert surface.strips[0].text[0] == "Speaker"

    controller.update(AudioState(outputs=state.outputs, default_output="speaker"))
    # one that is not there: back to the one shown
    broker.publish(f"{select}/set", "buds")
    await until(lambda: "buds" in published(broker, f"{select}/state"))
    await until(lambda: broker.last(f"{select}/state") == "Speaker")
    # the one shown, and one the strip does not have
    broker.publish(f"{select}/set", "Speaker")
    broker.publish(f"{select}/set", "Radio")
    await settle()
    controller.update(AudioState(outputs=state.outputs, default_output="speaker"))
    await until(lambda: broker.last(f"{select}/state") == "Speaker")
    assert len(backend.calls) == 1

    # elsewhere: Home Assistant follows
    controller.update(AudioState(outputs=state.outputs, default_output="phones"))
    await until(lambda: broker.last(f"{select}/state") == "Phones")
    controller.close()
    task.cancel()
    await finish_tasks()


async def test_a_new_mixer_publishes_the_choice_before_it_runs(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    """A new configuration on a connected bridge: the state of the choice goes out at once."""
    task = asyncio.create_task(bridge.run())
    await until(lambda: bridge.ready)
    rig = Rig(surface, parse_config(CHOICES_CONFIG + '[slots]\n1 = "out"\n[voip]\nprovider = "demo"\n'), bridge=bridge)
    rig.step(AudioState(outputs=(output("phones"),), default_output="phones"))
    await until(lambda: broker.last("homeassistant/select/xtouch/out_output/state") == "Phones")
    rig.mixer.close()
    task.cancel()
    await finish_tasks()


# -- the bound parts of an audio strip in Home Assistant ------------------------------------------------------------


def bound_strip(surface: RecordingSurface, bridge: MqttBridge, options: str) -> tuple[VolumeStrip, FakeCommands]:
    """The strip of the output channel `lights`, with the programs it runs."""
    commands = FakeCommands()
    env = StripEnv(FakeBackend(), BehaviorConfig(encoder_step=5, max_volume=100), bridge, commands=commands)
    (strip_config,) = strips_of(f'[channel.l]\ntype = "output"\ndevice = "speaker"\nlabel = "Lights"\n{options}')
    controller = build(strip_config, surface.strips[0], env, {}, "lights")
    assert isinstance(controller, VolumeStrip)
    return controller, commands


async def test_the_lcd_color_meter_and_leds_of_an_audio_strip_are_entities(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    options = (
        'lcd = "homeassistant"\ncolor = "homeassistant"\nmeter = "homeassistant"\nsolo = { led = "homeassistant" }'
    )
    strip, _ = bound_strip(surface, bridge, options)
    strip.update(SPEAKER)
    s = surface.strips[0]
    # not there yet: what the configuration says, and that Home Assistant is not there
    assert s.text == ["Lights", "offline"]
    assert s.color == Color.WHITE
    assert strip.held_meter("pre_fader") is None
    assert strip.meter_targets(SPEAKER) == set()

    await connect_audio(strip, bridge)
    assert broker.retained[topic("select", "color")] == "white"
    assert broker.retained[topic("number", "meter")] == "0"
    assert broker.retained[topic("select", "solo_led")] == "off"
    # no events: nothing of it is a button or a knob there
    assert topic("event", "buttons", "config") not in broker.retained
    broker.publish(topic("text", "bottom", "set"), "21 °C")
    broker.publish(topic("select", "color", "set"), "magenta")
    broker.publish(topic("number", "meter", "set"), "50")
    broker.publish(topic("select", "solo_led", "set"), "flash")
    await until(lambda: s.leds[Button.SOLO] == Led.FLASH)
    assert s.text == ["Lights", "21 °C"]
    assert s.color == Color.MAGENTA
    assert strip.held_meter("pre_fader") == Lit(7)
    # a notice still wins while it lasts, the volume while it is set
    strip.on_fader(0.4)
    assert s.text[1] == "40%"
    await settle()
    strip.update(SPEAKER)
    assert s.text[1] == "21 °C"
    # idle: dark, the LCD and the LEDs still Home Assistant's
    strip.update(AudioState())
    assert s.color == Color.BLACK
    assert s.text == ["Lights", "21 °C"]
    assert s.leds[Button.SOLO] == Led.FLASH
    strip.close()
    await finish_tasks()


async def test_a_bound_audio_strip_without_home_assistant_is_offline(surface: RecordingSurface) -> None:
    """The entities exist with `[mqtt]` only: built without a bridge (a test of the strip alone), they show nothing."""
    commands = FakeCommands()
    env = StripEnv(FakeBackend(), BehaviorConfig(), commands=commands)
    (config,) = strips_of(f'[channel.l]\ntype = "output"\ndevice = "speaker"\nfader = {{ set = "{SET} {{value}}" }}')
    strip = build(config, surface.strips[0], env, {}, "lights")
    assert isinstance(strip, VolumeStrip)
    assert strip.controls is None
    assert strip.entities == {}
    strip.close()


SET = "brightness -b"
WATCH = "brightness --watch"


async def test_a_value_of_a_program_is_a_number_of_home_assistant(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    fader = f'fader = {{ set = "{SET} {{value}}", watch = "{WATCH}", min = 0.1, max = 1.0 }}'
    strip, commands = bound_strip(surface, bridge, fader)
    strip.update(SPEAKER)
    await connect_audio(strip, bridge)
    discovery = json.loads(broker.retained[topic("number", "fader", "config")])
    assert (discovery["min"], discovery["max"]) == (0.1, 1.0)
    # a round step: the slider of Home Assistant sends round values
    assert discovery["step"] == 0.001
    # unknown yet: no state
    assert topic("number", "fader") not in broker.retained
    # the watch tells it: Home Assistant follows
    commands.print("0.5")
    await until(lambda: broker.retained.get(topic("number", "fader")) == "0.5")
    assert commands.runs == []
    # a change there runs `set`, and moves the fader
    broker.publish(topic("number", "fader", "set"), "0.8")
    await until(lambda: commands.runs == [["brightness", "-b", "0.8"]])
    await until(lambda: surface.strips[0].fader == protocol.fader_value((0.8 - 0.1) / 0.9))
    # a move goes to Home Assistant too
    strip.on_fader(1.0)
    await until(lambda: broker.retained.get(topic("number", "fader")) == "1")
    # nonsense from Home Assistant changes nothing
    broker.publish(topic("number", "fader", "set"), "bright")
    await settle()
    assert len(commands.runs) == 2
    strip.close()
    await finish_tasks()


async def test_a_value_of_an_encoder_is_a_number_in_its_steps(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    strip, commands = bound_strip(surface, bridge, f'encoder = {{ set = "{SET} {{value}}", min = 0, max = 10 }}')
    strip.update(SPEAKER)
    await connect_audio(strip, bridge)
    discovery = json.loads(broker.retained[topic("number", "encoder", "config")])
    assert (discovery["min"], discovery["max"], discovery["step"]) == (0, 10, 0.5)
    strip.on_encoder(2)
    await until(lambda: broker.retained.get(topic("number", "encoder")) == "1")
    assert commands.runs == [["brightness", "-b", "1"]]
    strip.close()
    await finish_tasks()


async def test_a_number_follows_the_value_of_another_look(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    fader = f'fader = {{ set = "{SET} {{value}}", watch = "{WATCH}", min = 0.1, max = 1.0 }}'
    strip, commands = bound_strip(surface, bridge, fader)
    strip.update(SPEAKER)
    await connect_audio(strip, bridge)
    old = strip.bound.fader
    assert old is not None
    other = ValueBinding.model_validate({"set": "other -b {value}", "watch": "other --watch", "min": 0.1, "max": 1.0})
    strip.set_look(dataclasses.replace(strip.look, parts=Parts(fader=other)))
    await settle()
    new = strip.bound.fader
    assert new is not None
    assert new is not old
    # the closed value has no number listening any more, the new one has
    assert strip.controls is not None
    link = strip.controls.values["fader"]
    assert link.value is new
    assert link.publish not in old.listeners
    assert link.publish in new.listeners
    commands.print("0.3")
    await until(lambda: broker.retained.get(topic("number", "fader")) == "0.3")
    broker.publish(topic("number", "fader", "set"), "0.7")
    await until(lambda: commands.runs == [["other", "-b", "0.7"]])
    strip.close()
    await finish_tasks()


async def test_an_encoder_number_has_a_round_step(
    surface: RecordingSurface, bridge: MqttBridge, broker: FakeBroker
) -> None:
    strip, _ = bound_strip(surface, bridge, f'encoder = {{ set = "{SET} {{value}}", min = 0.1, max = 1.0 }}')
    strip.update(SPEAKER)
    await connect_audio(strip, bridge)
    discovery = json.loads(broker.retained[topic("number", "encoder", "config")])
    # 5 % of 0.9, without the noise of floats (0.045000000000000005)
    assert discovery["step"] == 0.045
    strip.close()
    await finish_tasks()


async def test_parts_in_home_assistant_without_a_bridge_stay_offline(surface: RecordingSurface) -> None:
    """Simulate has no MQTT: the parts in Home Assistant show what they show while it is not there."""
    backend = FakeBackend()
    env = StripEnv(backend, BehaviorConfig(encoder_step=5, max_volume=100), commands=FakeCommands())
    fader_config, encoder_config = strips_of(
        '[channel.a]\ntype = "output"\ndevice = "speaker"\nlabel = "A"\nfader = "homeassistant"\n'
        'lcd = "homeassistant"\ncolor = "homeassistant"\nmeter = "homeassistant"\nsolo = { led = "homeassistant" }\n'
        '[channel.b]\ntype = "output"\ndevice = "speaker"\nlabel = "B"\nencoder = "homeassistant"\n'
    )
    on_fader = build(fader_config, surface.strips[0], env, {}, "a")
    on_encoder = build(encoder_config, surface.strips[1], env, {}, "b")
    assert isinstance(on_fader, VolumeStrip)
    assert isinstance(on_encoder, VolumeStrip)
    assert on_fader.controls is None
    assert on_encoder.controls is None
    on_fader.update(SPEAKER)
    on_encoder.update(SPEAKER)
    a, b = surface.strips[0], surface.strips[1]
    assert a.text == ["A", "offline"]
    assert a.color == Color.WHITE
    assert a.leds[Button.SOLO] == Led.OFF
    assert on_fader.held_meter("pre_fader") is None
    # the fader is Home Assistant's: a hand sets no volume and the motor stays; the encoder sets the volume
    fader = a.fader
    on_fader.on_fader(0.2)
    on_fader.on_touch(True)
    on_fader.on_touch(False)
    await settle()
    assert backend.calls == []
    assert a.fader == fader
    on_fader.on_encoder(-2)
    await until(lambda: backend.calls == [("set_device_volume", Direction.OUTPUT, "speaker", 40)])
    # the encoder is Home Assistant's: dark, and turning or pushing it does nothing
    assert b.ring == (0, RingMode.DOT)
    on_encoder.on_encoder(3)
    on_encoder.on_encoder_press(True)
    await settle()
    assert b.ring == (0, RingMode.DOT)
    assert len(backend.calls) == 1
    on_fader.close()
    on_encoder.close()
    await finish_tasks()


async def test_a_place_can_not_move_a_part_into_home_assistant(
    surface: RecordingSurface, bridge: MqttBridge, caplog: pytest.LogCaptureFixture
) -> None:
    """The entities are the channel's: a place's part in Home Assistant shows nothing, and the log says why, once."""
    strip, _ = bound_strip(surface, bridge, "")
    solo = ButtonSetup(led="homeassistant")
    parts = Parts(lcd="homeassistant", color="homeassistant", meter="homeassistant")
    look = dataclasses.replace(strip.look, parts=parts, buttons={Button.SOLO: solo})
    strip.set_look(look)
    strip.set_look(look)
    warnings = [record.getMessage() for record in caplog.records if "homeassistant" in record.getMessage()]
    assert warnings == [
        f'Lights: {part} = "homeassistant" works on the channel itself only, not on a place'
        for part in ("lcd", "color", "meter", "solo.led")
    ]
    strip.update(SPEAKER)
    assert surface.strips[0].text == ["Lights", "offline"]
    assert surface.strips[0].color == Color.WHITE
    strip.close()
    await finish_tasks()


@pytest.mark.parametrize(
    ("name", "options", "step"),
    [
        ("fader", {"min": 0.1, "max": 1.0}, 0.001),
        ("fader", {"min": 0, "max": 100}, 0.1),
        ("fader", {"min": 0.1, "max": 1.0, "step": 0.05}, 0.05),
        ("encoder", {"min": 0.1, "max": 1.0}, 0.009),
        ("encoder", {"min": 0, "max": 10, "step": 0.5}, 0.5),
    ],
)
def test_the_number_of_a_value_steps_by_its_step(
    env: StripEnv, name: str, options: dict[str, float], step: float
) -> None:
    binding = ValueBinding.model_validate({"set": "b {value}"} | options)
    assert value_step(name, binding, env) == step


async def test_the_strip_says_what_its_controls_do_once_home_assistant_is_there(
    strip: HomeAssistantStrip, bridge: MqttBridge, surface: RecordingSurface
) -> None:
    strip.update(AudioState())
    assert surface.strips[0].controls == {}

    await connect(strip, bridge)

    assert surface.strips[0].controls == {
        "fader": "Sets a number in Home Assistant.",
        "encoder": "Turn: a number in Home Assistant. Push: an event there.",
        "rec": "Sends an event to Home Assistant.",
        "solo": "Sends an event to Home Assistant.",
        "mute": "Sends an event to Home Assistant.",
        "select": "Sends an event to Home Assistant.",
    }
