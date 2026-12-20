"""
The configuration of channels, pools, states, slots and controls, and its checks: `Scene.of()` reads the sections
`[channel.*]`, `[pool.*]`, `[state.*]`, `[slots]` and `[controls]` of a file (other sections are not its business).
"""

import difflib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    ValidationError,
    field_validator,
    model_validator,
)

from xtouch_daemon.config.base import ConfigError, Meanings, error_message, error_path, error_place
from xtouch_daemon.config.bindings import (
    EASYEFFECTS,
    ENTITY,
    FADER_PUSH,
    HOME_ASSISTANT,
    TABLE,
    TARGET,
    TEXT,
    VALUE,
    WORD_TABLE_OR_EASYEFFECTS,
    ColorPart,
    CustomMeterPart,
    EasyEffectsBinding,
    EntityBinding,
    EntityValueBinding,
    LcdPart,
    LineBinding,
    RunAction,
    ServiceAction,
    ValueBinding,
    WatchBinding,
    entities_of,
    placeholders_of,
    programs_of,
    text_or_table,
)
from xtouch_daemon.config.names import Presets
from xtouch_daemon.config.presets import Kind, expand
from xtouch_daemon.config.values import Command, LitColorName
from xtouch_daemon.hardware import protocol
from xtouch_daemon.slots.expressions import RESERVED, Condition, ExpressionError, parse

AUTO = "auto"
"""The built-in pool of the applications and the people, who share its slots."""
APPS = "apps"
"""The built-in pool of the applications that play and have no slot (and `apps` channels without one)."""
PEOPLE = "people"
"""The built-in pool of the people in the voice chat without a slot of their own."""
DEVICES = "devices"
"""The built-in pool of the outputs and inputs that no channel has (a USB headset, Bluetooth speakers)."""
DEFAULT = "default"
BUILT_IN = (AUTO, APPS, PEOPLE, DEVICES)
AUTO_EXCLUDE = ("speech-dispatcher",)
"""What `apps` and `auto` never take unless `[pool.apps] exclude` says otherwise: the voice of screen readers."""
MEMBER_OPTIONS = frozenset({"kind", "channels", "match", "people", "exclude", "hold", "from", "order"})
"""Options of pools that are about their members and their slots, not about the look of their strips."""

STATE_DELAY_OFF = 3.0
"""Seconds a state stays on after its sources stopped, without `delay_off`."""
MODE_DELAY_OFF = 10.0
"""The same for modes (today's `switching.hold`)."""
ABSENT_AFTER = 3.0
"""Seconds a channel stays present after it had nothing to control any more, without `absent_after`."""

LOOK_OPTIONS = frozenset(
    {"label", "long_label", "color", "lit_when_idle", "rec", "solo", "meter", "meter_point", "mute_led"}
)
"""Options of a place that change only how a candidate looks there."""
PEOPLE_LOOK_OPTIONS = frozenset({"color", "meter", "meter_point", "mute_led"})
"""The options of a place of `people`: the strips of people show their names and have no Rec or Solo of their own."""
PEOPLE_POOL_OPTIONS = PEOPLE_LOOK_OPTIONS | {"talking_color", "max_volume"}
"""The look of the strips of people in `[pool.people]`: that of a place, and how they look talking and how loud."""
APP_OPTIONS = frozenset({"encoder", "min_volume", "max_volume"})
"""
Options of an `apps` or `auto` place for the applications without a channel it shows (an `encoder` that acts on the
application: `pick`, `media`, `volume`, `balance`); a channel's controls belong to the channel, the controls that
belong to the slot whatever it shows are in `[controls]`.
"""
DEVICE_OPTIONS = frozenset({"encoder", "min_volume", "max_volume", "select"})
"""Options of a `devices` place for the devices it shows (`encoder`: `volume` or `balance`; `select`)."""
CONTROLS = ("fader", "encoder", "select", "rec", "solo")
"""The controls `[controls]` can claim of a slot (not Mute: it stays with what the slot shows)."""
CONTROL_BUTTONS = ("select", "rec", "solo")
"""The buttons of `CONTROLS`: a press, an LED, or both."""
CONTROL_DISPLAYS = ("meter", "color", "lcd")
"""What `[controls]` can show on a slot instead of what the slot shows, besides the ring and the LEDs."""
CONTROL_PARTS = (*CONTROLS, *CONTROL_DISPLAYS)
"""Every part `[controls]` can claim of a slot."""
CONTROL_ACTIONS = re.compile(r"homeassistant|cycle_modes|next|mode:[a-z0-9_]+|toggle:[a-z0-9_]+")
"""The actions of a claimed button that are text; a launch is a table."""

_ID = re.compile(r"[a-z0-9_]+")


class _Section(BaseModel):
    # the docstrings of the fields are their descriptions, which the GUI shows as help
    model_config = ConfigDict(extra="forbid", frozen=True, use_attribute_docstrings=True)


class _Open(BaseModel):
    # the options of the strip that shows it (color, label, ...) are checked as those of a strip
    model_config = ConfigDict(extra="allow", frozen=True, use_attribute_docstrings=True)


def _presets_of(kind: Kind) -> AfterValidator:
    """Checks the presets of a list (unknown ones, or ones for another kind of list, are errors); keeps the list."""

    def check(value: tuple[str, ...]) -> tuple[str, ...]:
        expand(value, kind)
        return value

    return AfterValidator(check)


Streams = Annotated[tuple[str, ...], Presets(Kind.STREAMS), _presets_of(Kind.STREAMS)]
"""Parts of names of applications, and presets of them (`@browsers`)."""
Processes = Annotated[tuple[str, ...], Presets(Kind.PROCESSES), _presets_of(Kind.PROCESSES)]
"""Parts of names of processes, and presets of them (`@steam-games`)."""


class ChannelConfig(_Open):
    type: Literal["output", "input", "apps", "homeassistant", "custom", "person"]
    tags: tuple[str, ...] = ()
    """Words that group channels, for the conditions of slots (`present`) and the pools that take them."""
    in_pool: bool = True
    """
    While no slot shows the channel, its pool hands it out: an `apps` channel like an application (`apps`, `auto`),
    a `person` channel as one of the people (`people`, `auto`).
    """
    match: Streams = ()
    device: str | tuple[str, ...] | None = None
    choices: tuple[dict[str, Any], ...] = ()
    person: str | tuple[str, ...] | None = None
    absent_after: float = ABSENT_AFTER
    """Seconds the channel stays present after it had nothing to control any more."""
    keep_while_visible: bool = False
    """
    A window of the application on a screen keeps the channel present, after it played. `absent_after` counts from
    when the window is gone or hidden.
    """
    present_after: float = 0.0
    """
    Seconds the channel needs something to control before it counts as present. Keeps short sounds off the slots,
    e.g. `5` for the notifications of a chat.
    """
    needs_player: bool = False
    """
    The application's sound counts only while it also has a media player that plays or is paused. Keeps
    notification sounds off the slots, e.g. of a chat.
    """

    @model_validator(mode="before")
    @classmethod
    def _old_spellings(cls, data: Any) -> Any:
        if isinstance(data, Mapping) and "in_auto" in data:
            raise ValueError("in_auto is in_pool now")
        return data

    @model_validator(mode="after")
    def _of_its_type(self) -> ChannelConfig:
        if self.type == "apps" and not self.match:
            raise ValueError("an apps channel needs match")
        if self.type == "person" and not self.person:
            raise ValueError("a person channel needs person")
        return self

    @property
    def streams(self) -> tuple[str, ...]:
        """The parts of application names it takes (presets expanded)."""
        return expand(self.match, Kind.STREAMS)

    @property
    def devices(self) -> tuple[str, ...]:
        """The device names and patterns of an output or input: `device`, or those of its choices; () for any."""
        if self.choices:
            return tuple(str(choice["device"]) for choice in self.choices)
        if self.device is None:
            return ()
        return (self.device,) if isinstance(self.device, str) else self.device

    @property
    def people(self) -> tuple[str, ...]:
        if self.person is None:
            return ()
        return (self.person,) if isinstance(self.person, str) else self.person


Side = Literal["left", "right"]
"""The side a pool fills its slots from."""
SIDES = Meanings({"left": "Slot 1 first.", "right": "Slot 8 first."})


class PoolConfig(_Open):
    """`[pool.<id>]`: a pool of channels (without `kind`)."""

    channels: tuple[str, ...] = ()
    """The channels the pool hands out, by id or tag, in this order."""
    from_: Annotated[Side, SIDES] = Field("left", alias="from")
    """The side the pool fills its slots from."""

    @model_validator(mode="before")
    @classmethod
    def _of_channels(cls, data: Any) -> Any:
        _refuse(data, {"exclude": "an option of [pool.apps]", "hold": "an option of [pool.apps]"})
        _refuse(data, {"order": "an option of [pool.people]"})
        _refuse(data, {"match": "an option of kind apps", "people": "an option of kind people"})
        return data


class AppsPoolConfig(_Open):
    """`[pool.<id>]` with `kind = "apps"`: the applications of a group that play, one strip each."""

    kind: Literal["apps"]
    """What the pool hands out: `apps`, the applications that match, or `people`, listed people of the voice chat."""
    match: Streams = ()
    """The applications it takes: parts of names or binaries, ignoring case, or presets like `@music`."""
    exclude: Streams = ()
    """Applications it never takes, though they match."""
    from_: Annotated[Side, SIDES] = Field("left", alias="from")
    """The side the applications fill their slots from."""
    hold: float = 5.0
    """Seconds a slot keeps an application after it stopped playing."""

    @model_validator(mode="before")
    @classmethod
    def _of_apps_pool(cls, data: Any) -> Any:
        if isinstance(data, Mapping) and not data.get("match"):
            raise ValueError("match: kind apps needs match")
        _refuse(
            data,
            {"channels": "kind apps takes applications", "people": "an option of kind people", "order": "not here"},
        )
        return data


class PeoplePoolConfig(_Open):
    """`[pool.<id>]` with `kind = "people"`: listed people of the voice chat, one strip each."""

    kind: Literal["people"]
    """What the pool hands out: `apps`, the applications that match, or `people`, listed people of the voice chat."""
    people: tuple[str, ...] = ()
    """Who it takes, by name as in the voice chat (ignoring case); this is their order."""
    from_: Annotated[Side, SIDES] = Field("right", alias="from")
    """The side the people fill their slots from."""

    @field_validator("people", mode="before", json_schema_input_type=str | list[str])
    @classmethod
    def _one_or_several(cls, value: object) -> object:
        return (value,) if isinstance(value, str) else value

    @model_validator(mode="before")
    @classmethod
    def _of_people_pool(cls, data: Any) -> Any:
        if isinstance(data, Mapping) and not data.get("people"):
            raise ValueError("people: kind people needs people")
        _refuse(
            data,
            {
                "channels": "kind people takes people of the voice chat",
                "match": "an option of kind apps",
                "exclude": "an option of kind apps",
                "hold": "people stay absent_after seconds after they left",
                "order": "the list of people is their order",
            },
        )
        return data


class AppsConfig(_Open):
    """`[pool.apps]`: the applications that play and have no slot, and the look of their strips."""

    from_: Annotated[Side, SIDES] = Field("left", alias="from")
    """The side the applications fill their slots from, in `apps` and in `auto`."""
    exclude: Streams = AUTO_EXCLUDE
    """Applications that never get a slot of `apps` or `auto`."""
    hold: float = 5.0
    """Seconds a slot keeps an application after it stopped playing."""

    @model_validator(mode="before")
    @classmethod
    def _of_apps(cls, data: Any) -> Any:
        _refuse(
            data, {"channels": "apps takes the applications without a channel", "order": "an option of [pool.people]"}
        )
        return data


class PeopleConfig(_Open):
    """`[pool.people]`: the people of the voice chat, their order and the look of their strips."""

    from_: Annotated[Side, SIDES] = Field("right", alias="from")
    """The side the people fill their slots from, in `people` and in `auto`."""
    order: tuple[str, ...] = ()
    """
    The people by name or `person` channel, before the others. Those sit in the order they were first seen.
    """

    @model_validator(mode="before")
    @classmethod
    def _of_people(cls, data: Any) -> Any:
        if isinstance(data, Mapping) and ("launch" in data or "launch_when_running" in data):
            raise ValueError("launch: the strips of people have none; a launch is a control of a slot ([controls])")
        if isinstance(data, Mapping) and "label" in data:
            raise ValueError("label: only on a person channel; the strips of people show their names")
        _refuse(
            data,
            {
                "channels": "people takes the people of the voice chat",
                "exclude": "an option of [pool.apps]",
                "hold": "people stay absent_after seconds after they left",
            },
        )
        return data


class AutoConfig(_Open):
    """
    `[pool.auto]`: the look of the strips of the applications on its slots. The people on them look as
    `[pool.people]` says.
    """

    @model_validator(mode="before")
    @classmethod
    def _of_auto(cls, data: Any) -> Any:
        _refuse(
            data,
            {
                "exclude": "an option of [pool.apps] now",
                "hold": "an option of [pool.apps] now",
                "from": "auto fills from the sides of [pool.apps] and [pool.people]",
                "order": "an option of [pool.people]",
                "channels": "auto takes the applications and the people",
            },
        )
        return data


class DevicesConfig(_Open):
    """`[pool.devices]`: the outputs and inputs that no channel has, and the look of their strips."""

    from_: Annotated[Side, SIDES] = Field("left", alias="from")
    """The side the devices fill their slots from."""
    exclude: tuple[str, ...] = ()
    """Devices that never get a slot of `devices`, by node name or description; `*` and `?` are wildcards."""
    hold: float = 5.0
    """Seconds a slot keeps a device after it went, e.g. while Bluetooth headphones reconnect."""

    @field_validator("exclude", mode="before", json_schema_input_type=str | list[str])
    @classmethod
    def _one_or_several(cls, value: object) -> object:
        return (value,) if isinstance(value, str) else value

    @model_validator(mode="before")
    @classmethod
    def _of_devices(cls, data: Any) -> Any:
        _refuse(
            data,
            {
                "channels": "devices takes the outputs and inputs without a channel",
                "order": "an option of [pool.people]",
            },
        )
        return data


BUILT_IN_TYPES = (AppsConfig, PeopleConfig, AutoConfig, DevicesConfig)
type Pool = PoolConfig | AppsPoolConfig | PeoplePoolConfig | AppsConfig | PeopleConfig | AutoConfig | DevicesConfig


def _refuse(data: Any, options: Mapping[str, str]) -> None:
    """Refuses the options of `options` with their reasons, e.g. `hold` in `[pool.people]`."""
    if not isinstance(data, Mapping):
        return
    for name, reason in options.items():
        if name in data:
            raise ValueError(f"{name}: {reason}")


class Launch(_Section):
    launch: Annotated[tuple[str, ...], Field(min_length=1)]
    launch_when_running: bool = False


class ChannelControl(_Section):
    channel: str
    """
    The `custom` channel whose value the fader or the encoder sets. A fader sets the value of its fader. An encoder
    sets the value of its own encoder, else that of its fader. E.g. `screen_left`.
    """


def _kind_of_knob(value: object) -> str:
    if isinstance(value, ChannelControl) or (isinstance(value, Mapping) and "channel" in value):
        return "~channel"
    return text_or_table(value)


def _kind_of_action(value: object) -> str:
    if isinstance(value, Launch) or (isinstance(value, Mapping) and "launch" in value):
        return "~launch"
    if isinstance(value, ServiceAction) or (isinstance(value, Mapping) and "service" in value):
        return "~service"
    if isinstance(value, EasyEffectsBinding) or (isinstance(value, Mapping) and "easyeffects" in value):
        return EASYEFFECTS
    return "~run" if isinstance(value, Mapping | BaseModel) else TEXT


def _kind_of_button(value: object) -> str:
    if isinstance(value, ButtonClaim) or (
        isinstance(value, Mapping) and not {"launch", "run", "service", "easyeffects"} & set(value)  # pyright: ignore[reportUnknownArgumentType]
    ):  # pyright: ignore[reportUnknownArgumentType]
        return "~claim"
    return _kind_of_action(value)


type KnobControl = Annotated[
    Annotated[Literal["homeassistant"], Tag(TEXT)]
    | Annotated[ChannelControl, Tag("~channel")]
    | Annotated[ValueBinding, Tag(TABLE)]
    | Annotated[EntityValueBinding, Tag(ENTITY)],
    Discriminator(_kind_of_knob),
]
"""
What `[controls]` can make of a fader or an encoder: a number in Home Assistant, the value of a `custom` channel, a
value of your own, or of an entity of Home Assistant.
"""
type ButtonAction = Annotated[
    Annotated[str, Tag(TEXT)]
    | Annotated[Launch, Tag("~launch")]
    | Annotated[RunAction, Tag("~run")]
    | Annotated[ServiceAction, Tag("~service")]
    | Annotated[EasyEffectsBinding, Tag(EASYEFFECTS)],
    Discriminator(_kind_of_action),
]
"""
What a press of a button of `[controls]` does: an action of the slots, an application to start, a program, a
service of Home Assistant, or a switch or preset of EasyEffects.
"""

CLAIM_LEDS = Meanings(
    {
        "off": "The LED stays dark.",
        "press": "Shows what the press does: lit while its mode or state is on, while its application runs, or while "
        "what it switches in EasyEffects is on. Needs `press`.",
        "homeassistant": "Home Assistant sets it: a select of its own. Needs `[mqtt]`.",
    }
)
"""What the LED of a button of `[controls]` can show as a word."""
ClaimLedWord = Literal["off", "press", "homeassistant"]
type ClaimLed = Annotated[
    Annotated[Annotated[ClaimLedWord, CLAIM_LEDS], Tag(TEXT)]
    | Annotated[WatchBinding, Tag(TABLE)]
    | Annotated[EntityBinding, Tag(ENTITY)]
    | Annotated[EasyEffectsBinding, Tag(EASYEFFECTS)],
    WORD_TABLE_OR_EASYEFFECTS,
]
"""
What the LED of a button of `[controls]` shows: a word, the lines of a program of your own, an entity, or
EasyEffects.
"""


class ButtonClaim(_Section):
    """A button of `[controls]` as a table: what a press does, what its LED shows, or both."""

    press: ButtonAction | None = None
    """
    What a press does, whatever the slot shows: an action, an application to start, or a program to run. Unset: the
    press stays with what the slot shows.
    """
    led: ClaimLed | None = None
    """
    What the LED shows, whatever the slot shows. A `watch` or a `poll` lights it with each line `on`, `1`, `true` or
    `yes`, and flashes it on `flash`. Unset: what the press does.
    """

    @model_validator(mode="after")
    def _claims_something(self) -> ButtonClaim:
        if self.press is None and self.led is None:
            raise ValueError("a button takes press, led or both")
        if self.led == "press" and self.press is None:
            raise ValueError('led = "press" shows what the press does, but there is no press')
        return self


type ButtonControl = Annotated[
    Annotated[str, Tag(TEXT)]
    | Annotated[Launch, Tag("~launch")]
    | Annotated[RunAction, Tag("~run")]
    | Annotated[ServiceAction, Tag("~service")]
    | Annotated[EasyEffectsBinding, Tag(EASYEFFECTS)]
    | Annotated[ButtonClaim, Tag("~claim")],
    Discriminator(_kind_of_button),
]
"""
What `[controls]` can make of a button: what a press does (an action of the slots, an application to start, a program
to run), or a table of its press and its LED (`ButtonClaim`).
"""


class ControlsConfig(_Section):
    """
    Controls of a slot that act whatever it shows (`[controls]`), while `when` holds; of a list of them per slot the
    first whose `when` holds.
    """

    fader: KnobControl | None = None
    """
    What the fader of the slot sets, whatever the slot shows: a number in Home Assistant, the value of a `custom`
    channel, or a value of your own.
    """
    encoder: KnobControl | None = None
    """
    What the encoder of the slot sets, whatever the slot shows. The LED ring shows the value. E.g. `{ channel =
    "screen" }`.
    """
    select: ButtonControl | None = None
    """
    What Select does, whatever the slot shows: an action, an application to start, or a program to run. As a table,
    it takes a `press`, a `led` or both.
    """
    rec: ButtonControl | None = None
    """
    What Rec does, whatever the slot shows: an action, an application to start, or a program to run. As a table, it
    takes a `press`, a `led` or both.
    """
    solo: ButtonControl | None = None
    """
    What Solo does, whatever the slot shows: an action, an application to start, or a program to run. As a table, it
    takes a `press`, a `led` or both.
    """
    meter: CustomMeterPart | None = None
    """
    What the meter of the slot shows, whatever the slot shows: Home Assistant's level, or a number a program prints.
    """
    color: ColorPart | None = None
    """
    The backlight of the LCD of the slot, whatever the slot shows: a color, Home Assistant's, or the color a program
    prints.
    """
    lcd: LcdPart | None = None
    """
    The second line of the LCD of the slot, whatever the slot shows: Home Assistant's text, or the newest line a
    program prints.
    """
    when: str | None = None
    """The controls apply while this condition of states and modes holds, e.g. `not call`."""
    id: str | None = None
    """Names the Home Assistant entities of the slot's controls; by default `slot_<n>`."""

    @model_validator(mode="after")
    def _bound(self) -> ControlsConfig:
        if isinstance(self.fader, ValueBinding | EntityValueBinding) and self.fader.push is not None:
            raise ValueError(FADER_PUSH)
        for where, argv in self.programs.items():
            if "target" in placeholders_of(argv):
                raise ValueError(f"{where}: {TARGET} is for custom channels with targets")
        valued = any(
            isinstance(knob, ValueBinding | EntityValueBinding | ChannelControl) for knob in (self.fader, self.encoder)
        )
        for name in CONTROL_BUTTONS:
            action = self.press(name)
            if isinstance(action, RunAction) and "value" in placeholders_of(action.run) and not valued:
                raise ValueError(f"{self.press_place(name)}.run: {VALUE} needs a fader or an encoder bound to a value")
        return self

    @property
    def claimed(self) -> tuple[str, ...]:
        """The parts it claims, in the order of `CONTROL_PARTS`."""
        return tuple(name for name in CONTROL_PARTS if getattr(self, name) is not None)

    def press(self, button: str) -> str | Launch | RunAction | ServiceAction | EasyEffectsBinding | None:
        """What a press of the button (`select`, `rec`, `solo`) does; None: the press stays with what the slot shows."""
        value = getattr(self, button)
        return value.press if isinstance(value, ButtonClaim) else value

    def press_place(self, button: str) -> str:
        """Where the press of a button is in the entry: `select`, or `select.press` in a table."""
        return f"{button}.press" if isinstance(getattr(self, button), ButtonClaim) else button

    def led(self, button: str) -> ClaimLedWord | LineBinding | None:
        """What the LED of a button shows: its `led`, `press` with only a press, None while it is not claimed."""
        value = getattr(self, button)
        led = value.led if isinstance(value, ButtonClaim) and value.led is not None else "press"
        if value is None:
            return None
        # the LED of a press that switches EasyEffects shows what it switches
        return press if led == "press" and isinstance(press := self.press(button), EasyEffectsBinding) else led

    @property
    def taken(self) -> tuple[str, ...]:
        """The controls whose events it takes: the fader, the encoder, and the buttons with a press."""
        knobs = tuple(name for name in ("fader", "encoder") if getattr(self, name) is not None)
        return knobs + tuple(name for name in CONTROL_BUTTONS if self.press(name) is not None)

    @property
    def programs(self) -> dict[str, tuple[str, ...]]:
        """Its programs by where they are, e.g. `fader.set`, `select.run`, `rec.led.watch`, `meter.watch`."""
        bound: dict[str, object] = {name: getattr(self, name) for name in ("fader", "encoder", *CONTROL_DISPLAYS)}
        for name in CONTROL_BUTTONS:
            value = getattr(self, name)
            if isinstance(value, ButtonClaim):
                bound |= {f"{name}.press": value.press, f"{name}.led": value.led}
            else:
                bound[name] = value
        return {f"{at}.{option}": argv for at, part in bound.items() for option, argv in programs_of(part).items()}

    @property
    def entities(self) -> dict[str, EntityBinding | ServiceAction]:
        """Its parts and presses with entities of Home Assistant by where they are, e.g. `meter`, `select.press`."""
        bound: dict[str, object] = {name: getattr(self, name) for name in ("fader", "encoder", *CONTROL_DISPLAYS)}
        for name in CONTROL_BUTTONS:
            bound |= {f"{name}.press": self.press(name), f"{name}.led": self.led(name)}
        return entities_of(bound)

    @property
    def uses_home_assistant(self) -> bool:
        """Whether a part of it is in Home Assistant: it needs `[mqtt]`, and its entities are there."""
        parts = [getattr(self, name) for name in ("fader", "encoder", *CONTROL_DISPLAYS)]
        buttons = [part for name in CONTROL_BUTTONS for part in (self.press(name), self.led(name))]
        return HOME_ASSISTANT in parts + buttons


class StateCommand(WatchBinding):
    """A program of your own that tells whether a state is on: by the newest line it printed."""

    watch: Command | None = None
    """
    A program that runs all the time and prints a line per change. The state is on while the newest line is `on`,
    `1`, `true` or `yes`. E.g. `my-vpn-status --follow`.
    """
    poll: Command | None = None
    """
    A program that runs to its end every `every` seconds. The state is on while the last line it printed is `on`,
    `1`, `true` or `yes`. E.g. `"systemctl is-active --quiet sshd && echo on"`.
    """


class StateConfig(_Section):
    mode: bool = False
    """It is a mode: one mode is on at a time, the one with the highest `priority` whose sources are on."""
    label: str | None = None
    """What the LCDs show across the strips when the mode comes; by default its name."""
    color: LitColorName = "white"
    """The color of all LCDs while they show the label of the mode. Only for a mode."""
    priority: int = 0
    """Of several modes whose sources are on, the one with the highest priority is on."""
    apps: Streams = ()
    """On while one of these applications plays."""
    recording: Streams = ()
    """On while one of these applications records, e.g. with an open microphone."""
    voice_chat: bool = False
    """On while you are in a channel of the voice chat."""
    processes: Processes = ()
    """On while a process of one of these names runs."""
    devices: tuple[str, ...] = ()
    """On while one of these devices (outputs or inputs) is there."""
    channels: tuple[str, ...] = ()
    """On while one of these channels is present."""
    homeassistant: bool = False
    """On while its switch in Home Assistant is on. Needs `[mqtt]`."""
    command: StateCommand | None = None
    """On while a program of your own says `on`, `1`, `true` or `yes`: a `watch` or a `poll`."""
    when: str | None = None
    """On while this condition of other states holds, e.g. `call and not gaming`. Instead of sources."""
    delay_on: float = 0.0
    """Seconds its sources must be on before the state is."""
    delay_off: float | None = None
    """Seconds the state stays on after its sources went off; by default 3, for modes 10, for `when` 0."""
    persist: bool = False
    """An override lasts until you set it back, not only until the sources change."""

    @model_validator(mode="after")
    def _composed_or_sourced(self) -> StateConfig:
        if self.when is not None and self.has_sources:
            raise ValueError("when is not together with other sources: a state is either composed or has sources")
        return self

    @property
    def has_sources(self) -> bool:
        return bool(
            self.apps
            or self.recording
            or self.voice_chat
            or self.processes
            or self.devices
            or self.channels
            or self.homeassistant
            or self.command is not None
        )


class _File(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    channel: dict[str, ChannelConfig] = {}
    pool: dict[str, dict[str, Any]] = {}
    """Checked by `_parse_pools()`: each built-in pool has options of its own."""
    people: dict[str, Any] | None = None
    """Today's `[pool.people]`, refused with a pointer to it."""
    state: dict[str, StateConfig] = {}
    slots: dict[str, str | list[str | dict[str, Any]]] = {}
    controls: dict[str, dict[str, Any] | list[dict[str, Any]]] = {}
    """Checked by `_parse_controls()`, so that problems name their place (`controls.4`, `controls.4[1]`)."""


@dataclass(frozen=True)
class Candidate:
    """One entry of a stack: a channel or pool (None: `"-"`, nothing), maybe with a condition and options."""

    show: str | None
    when: Condition | None = None
    options: Mapping[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        shown = "-" if self.show is None else self.show
        return shown if self.when is None else f"{shown} if {self.when.text}"


@dataclass(frozen=True)
class Scene:
    """The checked configuration: channels, pools and states by id, and a stack per slot (1..8)."""

    channels: Mapping[str, ChannelConfig]
    pools: Mapping[str, Pool]
    """Every pool by id: the built-in ones (`auto`, `apps`, `people`) and the pools of channels."""
    states: Mapping[str, StateConfig]
    stacks: Mapping[int, tuple[Candidate, ...]]
    conditions: Mapping[str, Condition]
    """The conditions of composed states (`when`), by state."""
    controls: Mapping[int, tuple[ControlsConfig, ...]] = field(default_factory=dict)
    """The claimed controls by slot (1..8), in their order: the first whose `when` holds acts."""
    control_conditions: Mapping[tuple[int, int], Condition] = field(default_factory=dict)
    """Their `when`, by slot and index."""

    @classmethod
    def of(cls, data: Mapping[str, Any], chord: tuple[tuple[int, ...], str] | None = None) -> Scene:
        """
        From the data of a file; ConfigError with every problem it has. `chord` is the one of `[switching]`, its
        strips (from 1) and action, checked against the modes, states and `[controls]`.
        """
        try:
            file = _File.model_validate(data)
        except ValidationError as e:
            raise ConfigError("\n".join(_message(error) for error in e.errors())) from e
        problems: list[str] = []
        if file.people is not None:
            problems.append(
                "people: the section is [pool.people] now; the people sit on the slots whose stack names people or auto"
            )
        pools = _parse_pools(file.pool, problems)
        _check_ids(file, problems)
        conditions = _parse_conditions(file.state, problems)
        stacks = _parse_stacks(file.slots, file.channel, pools, problems)
        _check_chains(stacks, pools, problems)
        controls, control_conditions = _parse_controls(file, stacks, problems)
        _check_channel_buttons(file, problems)
        if chord is not None:
            strips, action = chord
            _check_action("switching.chord.action", action, file, problems, chord=True)
            for slot in strips:
                if any(entry.press("solo") is not None for entry in controls.get(slot, ())):
                    problems.append(
                        f"controls.{slot}.solo: the Solo buttons of the chord can't be claimed (switching.chord)"
                    )
        scene = cls(file.channel, pools, file.state, stacks, conditions, controls, control_conditions)
        scene._check_references(problems)
        if not problems:
            _check_loops(conditions, problems)
        if problems:
            raise ConfigError("\n".join(problems))
        return scene

    @cached_property
    def memo(self) -> dict[tuple[str, str], Any]:
        """
        What functions of the scene and a name worked out, by function and name (e.g. the channel of an application,
        `slots.inputs.owner_of()`): the scene does not change, and they run for each application at every step.
        At most `slots.inputs.MEMO_SIZE` answers (see `slots.inputs.remembered()`).
        """
        return {}

    @property
    def modes(self) -> tuple[str, ...]:
        """The modes in the order of the file, without `default`."""
        return tuple(name for name, state in self.states.items() if state.mode)

    @property
    def apps(self) -> AppsConfig:
        pool = self.pools[APPS]
        assert isinstance(pool, AppsConfig)
        return pool

    @property
    def people(self) -> PeopleConfig:
        pool = self.pools[PEOPLE]
        assert isinstance(pool, PeopleConfig)
        return pool

    @property
    def devices(self) -> DevicesConfig:
        pool = self.pools[DEVICES]
        assert isinstance(pool, DevicesConfig)
        return pool

    @property
    def apps_pools(self) -> tuple[str, ...]:
        """The pools of applications of your own, in the order of the file."""
        return tuple(name for name, pool in self.pools.items() if isinstance(pool, AppsPoolConfig))

    @property
    def people_pools(self) -> tuple[str, ...]:
        """The pools of people of your own, in the order of the file."""
        return tuple(name for name, pool in self.pools.items() if isinstance(pool, PeoplePoolConfig))

    @property
    def named(self) -> frozenset[str]:
        """The pools some slot names (in any stack): only those take members."""
        return frozenset(
            candidate.show for stack in self.stacks.values() for candidate in stack if candidate.show is not None
        )

    def taken_before(self, name: str) -> tuple[str, ...]:
        """
        What the `apps` channels before channel `name` in the file take (presets expanded): an application belongs to
        the first `apps` channel that matches it, so channel `name` leaves those out.
        """
        taken: list[str] = []
        for other, channel in self.channels.items():
            if other == name:
                break
            if channel.type == "apps":
                taken.extend(channel.streams)
        return tuple(taken)

    def channels_of(self, pool: str) -> tuple[str, ...]:
        """The channels of a pool of channels, in its order; none for the built-in pools."""
        config = self.pools[pool]
        return self.members_of(config.channels) if isinstance(config, PoolConfig) else ()

    def side(self, pool: str) -> Literal["left", "right"]:
        """The side a pool of channels, `apps` or `people` fills its slots from."""
        config = self.pools[pool]
        assert not isinstance(config, AutoConfig), "auto fills from the sides of apps and people"
        return config.from_

    def members_of(self, entries: Iterable[str]) -> tuple[str, ...]:
        """The channels of a list of ids and `#tags`, in its order (a tag's in the order of the file)."""
        result: dict[str, None] = {}
        for entry in entries:
            if entry.startswith("#"):
                result.update((name, None) for name, channel in self.channels.items() if entry[1:] in channel.tags)
            else:
                result[entry] = None
        return tuple(result)

    def _check_references(self, problems: list[str]) -> None:
        states = {*self.states, DEFAULT}
        known = {*self.channels, *self.pools}
        tags = {tag for channel in self.channels.values() for tag in channel.tags}
        uses: list[tuple[str, Condition]] = [
            (f"state.{name}.when", condition) for name, condition in self.conditions.items()
        ]
        uses += [
            (f"{_control_place(slot, index, len(self.controls[slot]))}.when", condition)
            for (slot, index), condition in self.control_conditions.items()
        ]
        uses += [
            (f"slots.{slot}[{index}]", candidate.when)
            for slot, stack in self.stacks.items()
            for index, candidate in enumerate(stack)
            if candidate.when is not None
        ]
        for where, condition in uses:
            for name in sorted(condition.states - states):
                problems.append(f'{where}: "{condition.text}": unknown state {name}{_did_you_mean(name, states)}')
            for target in sorted(t for t in condition.presence if t is not None and t not in known):
                problems.append(
                    f'{where}: "{condition.text}": {target} is no channel or pool{_undefined(target, known)}'
                )
            if where.startswith("state.") and condition.presence:
                problems.append(
                    f'{where}: "{condition.text}": present is only for candidates of slots, a state '
                    "takes channels with its source channels"
                )
            if where.startswith("controls.") and condition.presence:
                problems.append(f'{where}: "{condition.text}": present is only for candidates of slots')
        lists = [
            (f"pool.{name}.channels", pool.channels)
            for name, pool in self.pools.items()
            if isinstance(pool, PoolConfig)
        ]
        lists += [(f"state.{name}.channels", state.channels) for name, state in self.states.items()]
        for where, entries in lists:
            for entry in entries:
                if entry.startswith("#") and entry[1:] not in tags:
                    problems.append(f"{where}: no channel has the tag {entry[1:]}")
                elif not entry.startswith("#") and entry not in self.channels:
                    problems.append(f"{where}: {entry} is no channel")
        owners: dict[str, str] = {}
        for name, channel in self.channels.items():
            for person in channel.people:
                other = owners.setdefault(person.lower(), name)
                if other != name:
                    problems.append(f"channel.{name}: {person} is also a person of channel {other}")


def _parse_pools(raw: Mapping[str, Mapping[str, Any]], problems: list[str]) -> dict[str, Pool]:
    """The pools of the file, the built-in ones with their defaults: each built-in pool has options of its own."""
    pools: dict[str, Pool] = {}
    models: dict[str, type[Pool]] = {AUTO: AutoConfig, APPS: AppsConfig, PEOPLE: PeopleConfig, DEVICES: DevicesConfig}
    for name in (*BUILT_IN, *(name for name in raw if name not in BUILT_IN)):
        kind = raw.get(name, {}).get("kind")
        if name in BUILT_IN and kind is not None:
            problems.append(f"pool.{name}.kind: {name} is a built-in pool; kind is for pools of your own")
        if kind is None or name in BUILT_IN:
            model = models.get(name, PoolConfig)
        elif kind == "apps":
            model = AppsPoolConfig
        elif kind == "people":
            model = PeoplePoolConfig
        else:
            problems.append(f"pool.{name}.kind: {kind!r} is no kind of pool: apps or people (or none, for channels)")
            pools[name] = PoolConfig.model_validate({})
            continue
        try:
            pools[name] = model.model_validate(raw.get(name, {}))
        except ValidationError as e:
            for error in e.errors():
                where = ".".join(("pool", name, *map(str, error_path(error["loc"]))))
                problems.append(f"{where}: {error_message(error)}")
            # still a pool: the slots that show it have no problems of their own
            fallback: dict[str, Any] = {}
            if model is AppsPoolConfig:
                fallback = {"kind": "apps", "match": ["_"]}
            elif model is PeoplePoolConfig:
                fallback = {"kind": "people", "people": ["_"]}
            pools[name] = model.model_validate(fallback)
            continue
        if name in BUILT_IN or kind is not None:
            # the rest is the look of its strips: what a place of it takes
            own = {field.alias or key for key, field in model.model_fields.items()}
            look = {key: value for key, value in raw.get(name, {}).items() if key not in own}
            allowed = PEOPLE_POOL_OPTIONS if name == PEOPLE or model is PeoplePoolConfig else place_options(name, pools)
            problems.extend(
                f"pool.{name}: {problem}" for problem in _look_problems(name, look, allowed, f"[pool.{name}]")
            )
    return pools


def _parse_conditions(states: Mapping[str, StateConfig], problems: list[str]) -> dict[str, Condition]:
    conditions: dict[str, Condition] = {}
    for name, state in states.items():
        if state.when is not None:
            condition = _condition(f"state.{name}.when", state.when, problems)
            if condition is not None:
                conditions[name] = condition
    return conditions


def _parse_stacks(
    slots: Mapping[str, str | list[str | dict[str, Any]]],
    channels: Mapping[str, ChannelConfig],
    pools: Mapping[str, Pool],
    problems: list[str],
) -> dict[int, tuple[Candidate, ...]]:
    stacks: dict[int, tuple[Candidate, ...]] = {}
    for key, value in slots.items():
        if not key.isdigit() or not 1 <= int(key) <= protocol.STRIPS:
            problems.append(f"slots.{key}: a slot is a number from 1 to {protocol.STRIPS}")
            continue
        entries = [value] if isinstance(value, str) else value
        candidates = [
            _candidate(f"slots.{key}[{index}]", entry, channels, pools, problems) for index, entry in enumerate(entries)
        ]
        stacks[int(key)] = tuple(candidate for candidate in candidates if candidate is not None)
    for slot in range(1, protocol.STRIPS + 1):
        stack = stacks.get(slot, ())
        # a stack that can run out (its last candidate has a condition, or is a channel another slot may get) ends
        # in auto; "-" at the end makes the slot dark instead
        last = stack[-1] if stack else None
        if last is None or last.when is not None or (last.show is not None and last.show not in pools):
            stack = (*stack, Candidate(AUTO))
        stacks[slot] = stack
    return stacks


def _candidate(
    where: str,
    entry: str | dict[str, Any],
    channels: Mapping[str, ChannelConfig],
    pools: Mapping[str, Pool],
    problems: list[str],
) -> Candidate | None:
    if isinstance(entry, str):
        show, _, when = entry.partition(" if ")
        options: dict[str, Any] = {}
    else:
        options = dict(entry)
        show = options.pop("show", None)
        when = str(options.pop("when", ""))
        if not isinstance(show, str):
            problems.append(f"{where}: a candidate in table form needs show")
            return None
    show = show.strip()
    condition = _condition(where, when, problems) if when.strip() else None
    if show == "-":
        if options:
            problems.append(f"{where}: - (nothing) takes no options")
        if condition is not None and None in condition.presence:
            problems.append(f'{where}: "{condition.text}": present of - (nothing) means nothing')
        return Candidate(None, condition)
    if show not in channels and show not in pools:
        problems.append(f"{where}: {show} is no channel or pool{_undefined(show, [*channels, *pools])}")
        return None
    problems.extend(
        f"{where}: {problem}"
        for problem in _look_problems(show, options, place_options(show, pools), f"a place for {show}")
    )
    return Candidate(show, condition, options)


def _why_not(show: str, option: str, allowed: frozenset[str]) -> str:
    """Why a place of `show` doesn't take `option`, and where it goes instead: " (...)", or nothing."""
    if not allowed:
        return f" (its channels bring their own look: set it on them or in [pool.{show}])"
    if show == PEOPLE and option == "label":
        return " (only on a person channel; the strips of people show their names)"
    if show == DEVICES and option == "label":
        return " (its strips show the names of their devices)"
    if option == "label":
        return " (its strips show the names of their applications; [aliases] renames them)"
    if show == PEOPLE and option in LOOK_OPTIONS | APP_OPTIONS:
        return " (the strips of people show their names; people have no Rec, Solo or encoder of a place)"
    if option in APP_OPTIONS:
        return " (it belongs to the channel)"
    if option in {*CONTROLS, "launch", "launch_when_running", "id"}:
        return " (a control of the slot: [controls])"
    return ""


def _look_problems(show: str, options: Mapping[str, Any], allowed: frozenset[str], what: str) -> list[str]:
    """
    What is wrong with the options of a place of `show`, or of the built-in pool `show` (`what` says which): the
    `allowed` ones only, and no control of Home Assistant, which belongs to the slot.
    """
    problems = [
        f"{option} is no option of {what}{_why_not(show, option, allowed)}" for option in sorted(set(options) - allowed)
    ]
    if options.get("encoder") == "homeassistant":
        problems.append('encoder = "homeassistant" is a control of the slot: [controls]')
    # bindings belong to the channel (the encoder of the slot to [controls]): a place takes the words of a part
    for part in ("color", "meter"):
        if isinstance(options.get(part), Mapping):
            problems.append(f"{part}: a place takes a word; bind it on the channel")
    if isinstance(options.get("encoder"), Mapping):
        problems.append("encoder: a place takes a word; bind it on the channel or in [controls]")
    for button in ("select", "rec", "solo"):
        value = options.get(button)
        if isinstance(value, Mapping) and {"press", "hold"} & set(value):
            problems.append(
                f"{button}: a place sets only what its LED shows (led); what the button does belongs to the channel"
            )
        if isinstance(value, Mapping) and isinstance(value.get("led"), Mapping):
            problems.append(f"{button}.led: a place takes a word; bind it on the channel")
    return problems


def place_options(show: str, pools: Mapping[str, Pool] | None = None) -> frozenset[str]:
    """
    The options a place takes for what it shows: its look, and for `apps`, `auto` and `devices` how it acts on what it
    shows (the encoder, the volume range). `pools` tells what the pools of your own are.
    """
    pool = pools.get(show) if pools is not None else None
    if isinstance(pool, PoolConfig):
        # its channels bring their own look
        return frozenset()
    if show == PEOPLE or isinstance(pool, PeoplePoolConfig):
        return PEOPLE_LOOK_OPTIONS
    if show == DEVICES:
        return (LOOK_OPTIONS - {"label", "long_label"}) | DEVICE_OPTIONS
    if show in (APPS, AUTO) or isinstance(pool, AppsPoolConfig):
        return (LOOK_OPTIONS - {"label", "long_label"}) | APP_OPTIONS
    return LOOK_OPTIONS


def _check_chains(stacks: Mapping[int, tuple[Candidate, ...]], pools: Mapping[str, Pool], problems: list[str]) -> None:
    """
    A pool hands a slot it has no member for to the pool right below it: a pool of channels comes before the
    built-in pools there, since those take the channels that no pool of channels gives a slot.
    """
    for slot, stack in stacks.items():
        built_in: str | None = None
        for index, candidate in enumerate(stack):
            if candidate.show is None or not isinstance(pools.get(candidate.show), (*BUILT_IN_TYPES, PoolConfig)):
                built_in = None
            elif candidate.show in BUILT_IN:
                built_in = built_in or candidate.show
            elif built_in is not None:
                problems.append(
                    f"slots.{slot}[{index}]: {candidate.show} below {built_in}: a pool of channels goes above the "
                    "pools auto, apps, people and devices"
                )


def _check_ids(file: _File, problems: list[str]) -> None:
    seen: dict[str, str] = {}
    sections = (("channel", file.channel), ("pool", file.pool), ("state", file.state))
    for section, names in sections:
        for name in names:
            where = f"{section}.{name}"
            if not _ID.fullmatch(name):
                problems.append(f"{where}: an id is lower case letters, digits and _")
            elif name in RESERVED or name == DEFAULT or name.startswith(("state_", "slot_")):
                problems.append(f"{where}: {name} is reserved")
            elif section != "pool" and name in BUILT_IN:
                problems.append(f"{where}: {name} is a built-in pool")
            other = seen.setdefault(name, section)
            if other != section:
                problems.append(f"{where}: {name} is also a {other}; channels, pools and states share their ids")


def _control_place(slot: int, index: int, count: int) -> str:
    """Where a control is in the file: `controls.4`, or `controls.4[1]` in a list."""
    return f"controls.{slot}" if count == 1 else f"controls.{slot}[{index}]"


def _check_action(where: str, action: str, file: _File, problems: list[str], chord: bool = False) -> None:
    """An action of a button: of `[controls]`, or of the chord (no `homeassistant` there)."""
    modes = {name for name, state in file.state.items() if state.mode} | {DEFAULT}
    if not CONTROL_ACTIONS.fullmatch(action) or (chord and action in ("homeassistant", "next")):
        actions = "cycle_modes, mode:<id>, toggle:<state or mode>"
        problems.append(
            f"{where}: {action} is no action ({actions})"
            if chord
            else f"{where}: {action} is no action (homeassistant, next, {actions}, or {{ launch = [...] }})"
        )
    elif action.startswith("mode:") and action[5:] not in modes:
        problems.append(f"{where}: {action}: no mode {action[5:]}")
    elif action.startswith("toggle:") and action[7:] not in file.state:
        problems.append(f"{where}: {action}: no state or mode {action[7:]}")


def _check_channel_buttons(file: _File, problems: list[str]) -> None:
    """The actions of the buttons of channels that name modes and states (`mode:<id>`, `toggle:<state>`)."""
    for name, channel in file.channel.items():
        for button in ("select", "rec", "solo", "mute"):
            table = (channel.model_extra or {}).get(button)
            if not isinstance(table, Mapping):
                continue
            for part in ("press", "hold"):
                action = table.get(part)
                if isinstance(action, str) and (action == "cycle_modes" or action.startswith(("mode:", "toggle:"))):
                    _check_action(f"channel.{name}.{button}.{part}", action, file, problems)


def _parse_controls(
    file: _File, stacks: Mapping[int, tuple[Candidate, ...]], problems: list[str]
) -> tuple[dict[int, tuple[ControlsConfig, ...]], dict[tuple[int, int], Condition]]:
    """
    `[controls]` by slot, with their conditions. Their `id`s name entities like channel ids: in the same namespace,
    each on one slot only (the controls of a slot may share one); a candidate of a slot can't set the LED of a button
    one of the slot's controls claims.
    """
    controls: dict[int, tuple[ControlsConfig, ...]] = {}
    conditions: dict[tuple[int, int], Condition] = {}
    seen: dict[str, int] = {}
    taken = {*file.channel, *file.pool, *file.state, *BUILT_IN, DEFAULT}
    for key, value in file.controls.items():
        if not key.isdigit() or not 1 <= int(key) <= protocol.STRIPS:
            problems.append(f"controls.{key}: a slot is a number from 1 to {protocol.STRIPS}")
            continue
        slot = int(key)
        raw = value if isinstance(value, list) else [value]
        entries: list[ControlsConfig] = []
        for index, data in enumerate(raw):
            where = _control_place(slot, index, len(raw))
            try:
                config = ControlsConfig.model_validate(data)
            except ValidationError as e:
                problems.extend(f"{where}.{_message(error)}".replace(f"{where}.:", f"{where}:") for error in e.errors())
                continue
            entries.append(config)
            _check_control_parts(where, config, file, problems)
            if config.when is not None:
                condition = _condition(f"{where}.when", config.when, problems)
                if condition is not None:
                    conditions[(slot, index)] = condition
            if config.id is not None:
                _check_control_id(where, slot, config, taken, seen, problems)
            for position, candidate in enumerate(stacks.get(slot, ())):
                for button in ("rec", "solo"):
                    if button in candidate.options and getattr(config, button) is not None:
                        problems.append(
                            f"slots.{slot}[{position}]: {button}: the slot's controls claim it ([controls])"
                        )
        controls[slot] = tuple(entries)
    return controls, conditions


def _check_control_parts(where: str, config: ControlsConfig, file: _File, problems: list[str]) -> None:
    """What a control of `[controls]` claims: something; the actions of its buttons, the channels of its knobs."""
    if not config.claimed:
        problems.append(f"{where}: claims nothing ({', '.join(CONTROL_PARTS)})")
    for name in CONTROL_BUTTONS:
        action = config.press(name)
        if isinstance(action, str):
            _check_action(f"{where}.{config.press_place(name)}", action, file, problems)
    for name in ("fader", "encoder"):
        knob = getattr(config, name)
        if isinstance(knob, ChannelControl):
            _check_channel_control(f"{where}.{name}.channel", name, knob.channel, file, problems)


def _check_channel_control(where: str, part: str, name: str, file: _File, problems: list[str]) -> None:
    """A fader or an encoder of `[controls]` that sets the value of a channel: a `custom` channel with one."""
    channel = file.channel.get(name)
    if channel is None:
        problems.append(f"{where}: {name} is no channel{_undefined(name, file.channel)}")
        return
    if channel.type != "custom":
        problems.append(f"{where}: {name} is of type {channel.type}; only custom channels have a value")
        return
    options = channel.model_extra or {}
    if part == "fader" and not isinstance(options.get("fader"), Mapping):
        problems.append(f"{where}: {name} has no value for the fader: its fader is not bound to a program")
    elif part == "encoder" and not any(isinstance(options.get(own), Mapping) for own in ("fader", "encoder")):
        problems.append(
            f"{where}: {name} has no value for the encoder: neither its fader nor its encoder is bound to a program"
        )


def _check_control_id(
    where: str, slot: int, config: ControlsConfig, taken: set[str], seen: dict[str, int], problems: list[str]
) -> None:
    name = config.id
    assert name is not None
    if not config.uses_home_assistant:
        problems.append(f"{where}.id: names Home Assistant entities, but no control is for Home Assistant")
    if not _ID.fullmatch(name):
        problems.append(f"{where}.id: {name}: an id is lower case letters, digits and _")
    elif name in RESERVED or name.startswith(("state_", "slot_")):
        problems.append(f"{where}.id: {name} is reserved")
    elif name in taken:
        problems.append(f"{where}.id: {name} is also a channel, pool or state; they share their ids")
    other = seen.setdefault(name, slot)
    if other != slot:
        problems.append(f"{where}.id: {name} is also the id of controls of slot {other}")


def _check_loops(conditions: Mapping[str, Condition], problems: list[str]) -> None:
    done: set[str] = set()

    def visit(name: str, path: tuple[str, ...]) -> None:
        if name in path:
            loop = path[path.index(name) :]
            problems.append(f"states that refer to each other: {' -> '.join((*loop, name))}")
            return
        if name in done or name not in conditions:
            return
        for other in sorted(conditions[name].states):
            visit(other, (*path, name))
        done.add(name)

    for name in conditions:
        visit(name, ())


def _condition(where: str, text: str, problems: list[str]) -> Condition | None:
    try:
        return parse(text.strip())
    except ExpressionError as e:
        problems.append(f"{where}: {e} (at {e.position + 1}){_in_a_row(e, text)}")
        return None


def _undefined(name: str, known: Iterable[str]) -> str:
    """What to say about a channel or pool that does not exist: a typo, or one that is still to be defined."""
    known = list(known)
    return _did_you_mean(name, known) or f" (a channel is defined in [channel.{name}])"


def _in_a_row(error: ExpressionError, text: str) -> str:
    """The hint for two names side by side (`in call`): ids have no spaces, `and` and `or` join conditions."""
    token = text[error.position :].split(maxsplit=1)[0] if text[error.position :].strip() else ""
    if token.isidentifier() and token not in ("and", "or", "not", "if", "present"):
        return ": two names in a row. An id has no spaces (`in_call`), and `and` or `or` joins two conditions"
    return ""


def _did_you_mean(name: str, known: Iterable[str]) -> str:
    close = difflib.get_close_matches(name, sorted(known), n=1)
    return f" (did you mean {close[0]}?)" if close else ""


def _message(error: Any) -> str:
    return f"{error_place(error['loc'])}: {error_message(error)}"
