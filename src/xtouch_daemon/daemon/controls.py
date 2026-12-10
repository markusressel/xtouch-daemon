"""
The controls of the slots (`[controls]`, see docs/development/design/slots/slots.md): what a
fader, encoder or button of a slot does, and what its meter, color, second line of the LCD and LEDs show, whatever the
slot shows. Each entry is a claim on the `Desk`'s strip of the slot while its `when` holds (the first of a slot whose
`when` holds); a slot under a finger keeps its claim until it is let go. A claim shows what it claims (the fader, the
ring, the LEDs of its buttons, the meter, the color, the second line); the controller of what the slot shows shows the
rest. Their entities in Home Assistant and their watches are there for as long as the configuration, whatever the
slots show.
"""

import asyncio
import logging
from collections.abc import Callable, Mapping

from haad_mqtt_autodiscovery.entity import MQTTEntity
from haad_mqtt_autodiscovery.entity.number import MQTTNumber
from haad_mqtt_autodiscovery.entity.select import MQTTSelect
from haad_mqtt_autodiscovery.entity.text import MQTTText

from xtouch_daemon.audio.meter import Lit
from xtouch_daemon.config.bindings import (
    EasyEffectsBinding,
    EntityLevelBinding,
    EntityValueBinding,
    LevelBinding,
    LineBinding,
    RunAction,
    ServiceAction,
    ValueBinding,
    fill,
    placeholders_of,
)
from xtouch_daemon.config.values import ColorName, color_of
from xtouch_daemon.daemon.desk import Desk
from xtouch_daemon.hardware.protocol import METER_MAX, Button, Led, RingMode
from xtouch_daemon.hardware.strip import CLAIMABLE_BUTTONS, Claimable, Maskable, Strip
from xtouch_daemon.mqtt import MqttBridge
from xtouch_daemon.slots.model import DEFAULT, ChannelControl, ControlsConfig, Launch, Scene
from xtouch_daemon.strips.base import OFFLINE_TEXT, Identity, SlotActions
from xtouch_daemon.strips.bound import kind_of
from xtouch_daemon.strips.describe import action_text, sentence
from xtouch_daemon.strips.entity import Line, call_service, open_line, open_value, press_easyeffects
from xtouch_daemon.strips.homeassistant import COLORS, LEDS, EncoderLink, FaderLink, StripEntities, lit_of
from xtouch_daemon.strips.value import (
    BoundValue,
    ValueSource,
    color_of_line,
    led_of_line,
    level_of_line,
    run_program,
    value_text,
)
from xtouch_daemon.system.commands import Commands, SimulatedCommands
from xtouch_daemon.system.launch import LaunchButton, Launcher

_LOGGER = logging.getLogger(__name__)

HOME_ASSISTANT = "homeassistant"
BUTTONS: dict[Claimable, Button] = {name: button for button, name in CLAIMABLE_BUTTONS.items()}
PARTS: tuple[Claimable, ...] = ("fader", "encoder", *BUTTONS)
DISPLAYS: tuple[Maskable, ...] = ("meter", "color", "lcd")
"""What a claim can show besides the fader, the ring and the LEDs (`slots.model.CONTROL_DISPLAYS`)."""
WATCHED_COLOR: ColorName = "white"
"""The color of a claimed color in Home Assistant or of a watch until it is known."""


Actions = SlotActions
"""What the buttons of controls ask of the slots (the `SlotEngine`): modes and overrides."""


def key_of(slot: int, config: ControlsConfig) -> str:
    """What names the entities of controls: their `id`, else `slot_<n>`."""
    return config.id or f"slot_{slot}"


class ControlEntities:
    """
    The entities of the controls of a slot that share a key (`key_of()`), for every entry of the slot with it: a number
    for a fader, an encoder and a meter in Home Assistant, events for the touches and pushes of the fader and the
    encoder and the presses of buttons, a select for the color and for the LED of each button, and a text for the
    second line of the LCD.
    """

    def __init__(self, bridge: MqttBridge, identity: Identity, entries: list[ControlsConfig]):
        self.bridge = bridge
        entities = StripEntities(bridge, identity)

        def any_of(part: str) -> bool:
            return any(getattr(entry, part) == HOME_ASSISTANT for entry in entries)

        fader, encoder = any_of("fader"), any_of("encoder")
        pressed = [button for name, button in BUTTONS.items() if any(e.press(name) == HOME_ASSISTANT for e in entries)]
        lit = [button for name, button in BUTTONS.items() if any(_led_in_home_assistant(e, name) for e in entries)]
        self.fader = entities.number("fader") if fader else None
        self.encoder = entities.number("encoder") if encoder else None
        self.meter: MQTTNumber | None = entities.number("meter") if any_of("meter") else None
        self.color: MQTTSelect | None = entities.color() if any_of("color") else None
        self.bottom: MQTTText | None = entities.line("bottom") if any_of("lcd") else None
        event_types = [
            *(["fader_touched", "fader_released"] if fader else []),
            *(["encoder_pressed", "encoder_released"] if encoder else []),
            *(f"{button.name.lower()}_{action}" for button in pressed for action in ("pressed", "released")),
        ]
        self.events = entities.events(event_types) if event_types else None
        self.leds = {button: entities.led(button.name.lower()) for button in lit}
        numbers: list[MQTTEntity] = [entity for entity in (self.fader, self.encoder, self.meter) if entity is not None]
        self.entities: dict[MQTTEntity, str | None] = {
            **dict.fromkeys(numbers, "0"),
            **({self.color: WATCHED_COLOR} if self.color is not None else {}),
            **({self.bottom: ""} if self.bottom is not None else {}),
            **dict.fromkeys(self.leds.values(), "off"),
            **({self.events: None} if self.events is not None else {}),
        }
        self.watched: list[MQTTEntity] = [entity for entity in self.entities if entity is not self.events]

    def watch(self, on_change: Callable[[], None]) -> None:
        for entity in self.watched:
            self.bridge.watch(entity, lambda _: on_change())

    def close(self) -> None:
        for entity in self.watched:
            self.bridge.unwatch(entity)


def _led_in_home_assistant(entry: ControlsConfig, button: str) -> bool:
    """Whether Home Assistant sets the LED of a button: by its `led`, or by a press there that the LED shows."""
    led = entry.led(button)
    return led == HOME_ASSISTANT or (led == "press" and entry.press(button) == HOME_ASSISTANT)


class SlotClaim:
    """
    One entry of the controls of a slot: the controls it takes (`taken`, their events come to it), what they do, and
    what it shows on the strip of the device (`shown`, `show()`): what it takes, the LEDs it claims, the meter, the
    color, the second line of the LCD. Its watches run for as long as the configuration.
    """

    def __init__(
        self,
        slot: int,
        index: int,
        config: ControlsConfig,
        strip: Strip,
        entities: ControlEntities | None,
        actions: Actions,
        launcher: Launcher,
        processes: Callable[[], frozenset[str]],
        encoder_step: int,
        sources: Mapping[str, ValueSource],
        commands: Commands,
        on_change: Callable[[], None],
    ):
        self.slot = slot
        self.config = config
        self.strip = strip
        self.entities = entities
        self.actions = actions
        self.processes = processes
        self.what = f"controls.{slot}" + (f"[{index}]" if index else "")
        self.taken: frozenset[Claimable] = frozenset(part for part in PARTS if part in config.taken)
        """The controls whose events come to it."""
        self.shown: frozenset[Maskable] = frozenset(
            {
                *(part for part in ("fader", "encoder", *DISPLAYS) if getattr(config, part) is not None),
                *(name for name in BUTTONS if config.led(name) is not None),
            }
        )
        """The parts it shows on the strip of the device instead of what the slot shows."""
        self.fader: FaderLink | None = None
        self.encoder: EncoderLink | None = None
        if config.fader == HOME_ASSISTANT:
            assert entities is not None
            assert entities.fader is not None
            self.fader = FaderLink(strip, entities.fader)
        if config.encoder == HOME_ASSISTANT:
            assert entities is not None
            assert entities.encoder is not None
            self.encoder = EncoderLink(strip, entities.encoder, encoder_step)
        self.commands = commands
        self._on_change = on_change
        # the values of custom channels: the channels own them, a claim only moves and shows them; a value of its own
        # the claim owns
        self._fader_source = sources[config.fader.channel] if isinstance(config.fader, ChannelControl) else None
        self._encoder_source = sources[config.encoder.channel] if isinstance(config.encoder, ChannelControl) else None
        self._own = {
            part: open_value(binding, commands, encoder_step, f"{self.what}.{part}")
            for part in ("fader", "encoder")
            if isinstance(binding := getattr(config, part), ValueBinding | EntityValueBinding)
        }
        for source in dict.fromkeys(s for s in (self._fader_source, self._encoder_source) if s is not None):
            source.listeners.append(self._switched)
        self._subscribed: list[BoundValue] = []
        self._subscribe()
        self._touched = False
        """Whether the fader is under a finger: the value it sets now waits for it (also after a switch)."""
        self._touched_value: BoundValue | None = None
        """The value this claim's finger holds: the only one whose `touched` it sets and clears."""
        self.launches = {
            button: LaunchButton(action.launch, launcher, self.what, action.launch_when_running)
            for name, button in BUTTONS.items()
            if isinstance(action := config.press(name), Launch)
        }
        self.lines: dict[str, Line] = {}
        """The watches and entities of what it shows, by part: `meter`, `color`, `lcd`, `select.led`, ..."""
        watches: dict[str, object] = {part: getattr(config, part) for part in DISPLAYS}
        watches |= {f"{name}.led": config.led(name) for name in BUTTONS}
        for part, binding in watches.items():
            if isinstance(binding, LineBinding):
                line = self.lines[part] = open_line(binding, commands, f"{self.what}.{part}", kind_of(part))
                line.listeners.append(self._watched)
        self._color: ColorName = WATCHED_COLOR
        """The last color the watch (or the entity) of `color` named: a line that is no color keeps it."""
        if (color := self.lines.get("color")) is not None and (name := color_of_line(color.line or "")) is not None:
            self._color = name
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def command_fader(self) -> BoundValue | None:
        """The value the fader sets: of a custom channel, or of its own."""
        if self._fader_source is not None:
            return self._fader_source.fader_value()
        return self._own.get("fader")

    @property
    def command_encoder(self) -> BoundValue | None:
        """The value the encoder sets: of a custom channel (its encoder's, else its fader's), or of its own."""
        if self._encoder_source is not None:
            return self._encoder_source.encoder_value() or self._encoder_source.fader_value()
        return self._own.get("encoder")

    def _subscribe(self) -> None:
        """Follows the values it sets now."""
        values = list(dict.fromkeys(v for v in (self.command_fader, self.command_encoder) if v is not None))
        for value in self._subscribed:
            if value not in values:
                value.listeners.remove(self._value_changed)
        for value in values:
            if value not in self._subscribed:
                value.listeners.append(self._value_changed)
        self._subscribed = values

    def _value_changed(self) -> None:
        # its own listener on each value, so that it removes only its own
        self._on_change()

    def _watched(self) -> None:
        color = self.lines.get("color")
        if color is not None and (name := color_of_line(color.line or "")) is not None:
            self._color = name
        self._on_change()

    def _switched(self) -> None:
        # a custom channel switched to another target: other values; the finger on the fader goes over to the new one
        if self._touched:
            self._hold(self.command_fader)
        self._subscribe()
        self._on_change()

    def action(self, button: Button) -> str | Launch | RunAction | ServiceAction | EasyEffectsBinding | None:
        """What a press of the button does; None for one it leaves to what the slot shows."""
        return self.config.press(CLAIMABLE_BUTTONS[button]) if button in CLAIMABLE_BUTTONS else None

    @property
    def connected(self) -> bool:
        """Whether Home Assistant is there with the states of the numbers it takes (always, without any)."""
        links = [link for link in (self.fader, self.encoder) if link is not None]
        return not links or (
            self.entities is not None
            and self.entities.bridge.ready
            and None not in [link.out.current for link in links]
        )

    def describe(self) -> dict[str, str]:
        """What each control it takes does, in a line for the tooltip of the virtual device."""
        described: dict[str, str] = {}
        config = self.config
        for part in ("fader", "encoder"):
            if part in self.taken:
                described[part] = self._describe_knob(part, getattr(config, part))
        for name in BUTTONS:
            action = config.press(name) if name in self.taken else None
            if action is not None and (text := action_text(action)) is not None:
                described[name] = sentence(text)
        return described

    @staticmethod
    def _describe_knob(part: str, binding: object) -> str:
        """What a fader or an encoder of the controls does."""
        if isinstance(binding, ChannelControl):
            what = f"the value of the channel {binding.channel}"
            return f"Sets {what}." if part == "fader" else f"Turn: {what}. Push: sets its push value, if it has one."
        if binding == HOME_ASSISTANT:
            return (
                "Sets a number in Home Assistant."
                if part == "fader"
                else "Turn: a number in Home Assistant. Push: an event there."
            )
        if part == "fader":
            return "Sets a value with a program of your own."
        push = " Push: sets a value." if getattr(binding, "push", None) is not None else ""
        return f"Turn: a value, with a program of your own.{push}"

    # -- showing --------------------------------------------------------------------------------------------------

    def show(self) -> None:
        """
        Shows what it claims on the strip of the device: the fader, the ring, the LEDs of its buttons, the color, the
        second line of the LCD. The meter shows at the desk's pace (`meter_level()`).
        """
        connected = self.connected
        if self.fader is not None and connected:
            self.fader.show()
        if self.encoder is not None:
            self.strip.set_ring(*(self.encoder.ring() if connected else (0, RingMode.DOT)))
        if self.command_fader is not None and not self.command_fader.touched:
            fraction = self.command_fader.fraction()
            if fraction is not None:
                self.strip.set_fader(fraction)
        if self.command_encoder is not None:
            self.strip.set_ring(*self.command_encoder.ring())
        for name, button in BUTTONS.items():
            if (led := self.config.led(name)) is not None:
                self.strip.set_led(button, self._led(button, name, led))
        if self.config.color is not None:
            self.strip.set_color(color_of(self._color_name()))
        if self.config.lcd is not None:
            self.strip.set_text(1, self._second_line())

    def _led(self, button: Button, name: str, led: str | LineBinding) -> Led:
        if isinstance(led, LineBinding):
            line = self.lines[f"{name}.led"].line
            return led_of_line(line) if line is not None else Led.OFF
        if led == HOME_ASSISTANT:
            return self._home_assistant_led(button)
        if led == "off":
            return Led.OFF
        action = self.config.press(name)
        assert action is not None, 'led = "press" needs a press (checked when the file is loaded)'
        return self._press_led(button, action)

    def _home_assistant_led(self, button: Button) -> Led:
        assert self.entities is not None
        state = self.entities.leds[button].target_state
        return LEDS.get(state or "", Led.OFF) if self.entities.bridge.ready else Led.OFF

    def _press_led(self, button: Button, action: str | Launch | RunAction | ServiceAction | EasyEffectsBinding) -> Led:
        """What the LED shows for what the press does."""
        if isinstance(action, RunAction | ServiceAction | EasyEffectsBinding):
            # (the LED of a press that switches EasyEffects shows its line: `ControlsConfig.led()`)
            return Led.OFF
        if isinstance(action, Launch):
            launch = self.launches[button]
            return launch.led(launch.program_runs(self.processes()))
        if action == HOME_ASSISTANT:
            return self._home_assistant_led(button)
        if action == "cycle_modes":
            return Led.ON if self.actions.mode != DEFAULT else Led.OFF
        if action == "next":
            return Led.OFF
        if action.startswith("mode:"):
            return Led.ON if self.actions.mode == action.removeprefix("mode:") else Led.OFF
        return Led.ON if self.actions.value(action.removeprefix("toggle:")) else Led.OFF

    def _color_name(self) -> ColorName:
        """The claimed color: its name, Home Assistant's, or the last a watch printed (white until either is known)."""
        color = self.config.color
        if isinstance(color, LineBinding):
            return self._color
        if color == HOME_ASSISTANT:
            assert self.entities is not None
            entity = self.entities.color
            assert entity is not None
            ready = self.entities.bridge.ready
            return COLORS.get(entity.target_state or "", WATCHED_COLOR) if ready else WATCHED_COLOR
        assert color is not None
        return color

    def _second_line(self) -> str:
        """The claimed second line of the LCD: the newest line of its watch, or Home Assistant's text (else offline)."""
        if isinstance(self.config.lcd, LineBinding):
            return self.lines["lcd"].line or ""
        assert self.entities is not None
        entity = self.entities.bottom
        assert entity is not None
        return (entity.target_state or "") if self.entities.bridge.ready else OFFLINE_TEXT

    def meter_level(self) -> Lit | None:
        """The level of the claimed meter, over its LEDs: a watch's or Home Assistant's; None while it is not known."""
        meter = self.config.meter
        if isinstance(meter, LevelBinding | EntityLevelBinding):
            line = self.lines["meter"].line
            level = level_of_line(line, meter.min, meter.max) if line is not None else None
            return Lit(round(level * METER_MAX)) if level is not None else None
        if meter == HOME_ASSISTANT:
            assert self.entities is not None
            entity = self.entities.meter
            assert entity is not None
            return lit_of(entity.target_state) if self.entities.bridge.ready else None
        return None

    # -- the device -----------------------------------------------------------------------------------------------

    # the desk hands it only the controls it takes: a fader and an encoder in Home Assistant or bound to a value

    # a value of a custom channel that is not there (None) does nothing

    def on_fader(self, fraction: float) -> None:
        if self.fader is None:
            if (value := self.command_fader) is not None:
                value.moved(fraction)
        elif self.connected:
            self.fader.moved(fraction)

    def on_touch(self, touched: bool) -> None:
        if self.fader is None:
            self._touched = touched
            self._hold(self.command_fader if touched else None)
            if not touched:
                # let go, it stays where the hand left it
                self.show()
            return
        self.fader.touch(touched)
        self._event("fader_touched" if touched else "fader_released")

    def _hold(self, value: BoundValue | None) -> None:
        """
        Moves the finger of the fader to `value` (None: lets go): it clears only the touch it set, not the one of the
        channel's own fader on its slot or of an encoder that steps the same value.
        """
        if self._touched_value is value:
            return
        if self._touched_value is not None:
            self._touched_value.touch(False)
        if value is not None:
            value.touch(True)
        self._touched_value = value

    def on_encoder(self, steps: int) -> None:
        if self.encoder is None:
            if (value := self.command_encoder) is not None:
                value.turn(steps)
        elif self.connected:
            self.encoder.turn(steps)

    def on_encoder_press(self, pressed: bool) -> None:
        if self.encoder is None:
            if (value := self.command_encoder) is not None:
                value.push(pressed)
            return
        self._event("encoder_pressed" if pressed else "encoder_released")

    def cancel_press(self, button: Button) -> None:
        """(A claim's press acts at once, and a claim can't take the press of Solo on the slots of the chord.)"""

    def on_button(self, button: Button, pressed: bool, contested: bool = False) -> None:
        action = self.action(button)
        if action == HOME_ASSISTANT:
            self._event(f"{button.name.lower()}_{'pressed' if pressed else 'released'}")
            return
        if not pressed or action is None:
            return
        if isinstance(action, RunAction):
            self._run(button, action)
        elif isinstance(action, ServiceAction):
            call_service(self.commands, action, f"{self.what}.{button.name.lower()}")
        elif isinstance(action, EasyEffectsBinding):
            press_easyeffects(self.commands, action, f"{self.what}.{button.name.lower()}")
        elif isinstance(action, Launch):
            launch = self.launches[button]
            launch.press(launch.program_runs(self.processes()))
            self.show()
        elif action == "cycle_modes":
            self.actions.cycle_modes()
        elif action == "next":
            self.actions.next_app(self.slot)
        elif action.startswith("mode:"):
            self.actions.choose_mode(action.removeprefix("mode:"))
        else:
            self.actions.toggle(action.removeprefix("toggle:"))

    def _run(self, button: Button, action: RunAction) -> None:
        """Runs the program of a button; `{value}`: the first known value of its fader, else of its encoder."""
        what = f"{self.what}.{button.name.lower()}"
        known = next(
            (v.value for v in (self.command_fader, self.command_encoder) if v is not None and v.value is not None),
            None,
        )
        if known is None and "value" in placeholders_of(action.run):
            _LOGGER.warning(f"{what}: no value yet for {{value}}, so {action.run[0]} does not run")
            return
        run_program(
            self.commands, fill(action.run, **({"value": value_text(known)} if known is not None else {})), what
        )

    def _event(self, event_type: str) -> None:
        if self.entities is None or self.entities.events is None or not self.entities.bridge.ready:
            return
        task = asyncio.create_task(self.entities.events.trigger(event_type), name=f"{self.what}: {event_type}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def close(self) -> None:
        """Lets go of what it follows and ends its programs: once, by its `Controls`."""
        for link in (self.fader, self.encoder):
            if link is not None:
                link.close()
        for value in self._subscribed:
            value.listeners.remove(self._value_changed)
        self._subscribed = []
        for source in dict.fromkeys(s for s in (self._fader_source, self._encoder_source) if s is not None):
            source.listeners.remove(self._switched)
        for value in self._own.values():
            value.close()
        for line in self.lines.values():
            line.close()
        for task in self._tasks:
            task.cancel()


class Controls:
    """
    The `[controls]` of a configuration on the desk: per slot its entries, the one that acts now as a claim on the
    strip of the slot (`apply()`), and their entities.
    """

    def __init__(
        self,
        scene: Scene,
        desk: Desk,
        actions: Actions,
        bridge: MqttBridge | None,
        launcher: Launcher,
        processes: Callable[[], frozenset[str]],
        encoder_step: int,
        sources: Mapping[str, ValueSource] | None = None,
        commands: Commands | None = None,
    ):
        """
        `sources` have the values of the custom channels, by channel, for the faders and encoders that name one;
        `commands` runs the programs of the controls (by default only their `watch`, as on a twin).
        """
        self.scene = scene
        self.desk = desk
        self.on_change: Callable[[], None] = lambda: None
        """Called when Home Assistant, a hand or a `watch` changed one of their values."""
        self.entities: dict[MQTTEntity, str | None] = {}
        """Their entities in Home Assistant, for the MQTT bridge."""
        self.commands = commands if commands is not None else SimulatedCommands()
        """Runs the programs of the claims: they start them in its tasks (`wait_closed()`)."""
        self._links: list[ControlEntities] = []
        self._closed = False
        self.claims: dict[int, tuple[SlotClaim, ...]] = {}
        for slot, entries in scene.controls.items():
            by_key: dict[str, ControlEntities] = {}
            for key in dict.fromkeys(key_of(slot, entry) for entry in entries):
                with_key = [entry for entry in entries if key_of(slot, entry) == key]
                if not any(entry.uses_home_assistant for entry in with_key):
                    continue
                assert bridge is not None, "controls in Home Assistant need [mqtt] (checked when the file is loaded)"
                name = key if key != f"slot_{slot}" else f"Slot {slot}"
                entities = by_key[key] = ControlEntities(bridge, Identity(key, name), with_key)
                entities.watch(lambda: self.on_change())
                self._links.append(entities)
                self.entities |= entities.entities
            self.claims[slot] = tuple(
                SlotClaim(
                    slot,
                    index,
                    entry,
                    desk.surface.strips[slot - 1],
                    by_key.get(key_of(slot, entry)),
                    actions,
                    launcher,
                    processes,
                    encoder_step,
                    sources or {},
                    self.commands,
                    self._changed,
                )
                for index, entry in enumerate(entries)
            )
        self.active: dict[int, SlotClaim | None] = dict.fromkeys(self.claims)
        """The claim on each slot with controls, None while none of its entries' `when` holds."""

    def _changed(self) -> None:
        self.on_change()

    @property
    def launches(self) -> bool:
        """Whether a button launches an application: then the processes are watched."""
        return any(claim.launches for claims in self.claims.values() for claim in claims)

    def apply(self, states: Mapping[str, bool]) -> None:
        """
        Puts on each slot the first entry whose `when` holds in `states`; a slot under a finger keeps its claim until
        it is let go.
        """
        held = self.desk.held_slots()
        for slot, claims in self.claims.items():
            if slot in held:
                continue
            active = next(
                (
                    claim
                    for index, claim in enumerate(claims)
                    if (condition := self.scene.control_conditions.get((slot, index))) is None
                    or condition.holds(states, lambda _: False)
                ),
                None,
            )
            if active is not self.active[slot]:
                _LOGGER.debug(f"Slot {slot}: controls {active.what if active is not None else 'none'}")
                self.active[slot] = active
                self.desk.claim(slot - 1, active)

    def taken(self, slot: int) -> frozenset[Claimable]:
        """The controls of a slot (from 1) that its controls take now."""
        claim = self.active.get(slot)
        return claim.taken if claim is not None else frozenset()

    def shown(self, slot: int) -> frozenset[Maskable]:
        """The parts of a slot (from 1) that its controls show now."""
        claim = self.active.get(slot)
        return claim.shown if claim is not None else frozenset()

    def show(self) -> None:
        for slot, claim in self.active.items():
            strip = self.desk.surface.strips[slot - 1]
            strip.set_claimed(claim.describe() if claim is not None else {})
            if claim is not None:
                claim.show()

    def close(self) -> None:
        """Hands the slots back and ends the claims and their entities; again, it does nothing."""
        if self._closed:
            return
        self._closed = True
        for slot, claim in self.active.items():
            if claim is not None:
                self.desk.claim(slot - 1, None)
                self.desk.surface.strips[slot - 1].set_claimed({})
        for claims in self.claims.values():
            for claim in claims:
                claim.close()
        for entities in self._links:
            entities.close()
