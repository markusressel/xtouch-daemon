"""
What the buttons Select, Rec and Solo of a strip do (see docs/development/design/channel-form.md): a table each with
what a press does, what a hold does (longer than HOLD_TIME) and what its LED shows. `select = true`/`false` and
`rec = "recording"` (an indicator) are shorthands: the first sets `press`, the second `led`.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, BeforeValidator, Discriminator, Field, Tag, field_validator

from xtouch_daemon.config.base import Meanings, Model
from xtouch_daemon.config.bindings import (
    ENTITY,
    TABLE,
    TEXT,
    WORD_OR_TABLE,
    EntityBinding,
    RunAction,
    ServiceAction,
    WatchBinding,
    describe_part,
)
from xtouch_daemon.config.values import INDICATORS, LAUNCH_WHEN_RUNNING_HELP, Command, Indicator

HOLD_TIME = 0.5
"""Seconds a button is held before its `hold` acts; a shorter press does `press`."""

ButtonName = Literal["select", "rec", "solo"]
BUTTON_NAMES: tuple[ButtonName, ...] = get_args(ButtonName)

ACTIONS = Meanings(
    {
        "default": "Makes the device shown the default; when it is, the next one of `device` or `choices`.",
        "next": "The strip shows (and controls) the next one of `device` or `choices` that is there; the default "
        "stays.",
        "profile": "Switches the sound card to the next of `profiles`.",
        "launch": "Starts `launch`.",
        "talk": "Mute is off while the button is held: push to talk. For inputs.",
        "mute_others": "The other strips are muted while the button is held: a solo.",
        "homeassistant": "The button belongs to Home Assistant: an event for each press and release. Needs `[mqtt]`.",
        "cycle_modes": "The next mode, as the chord picks it.",
        "easyeffects": "Switches EasyEffects on or off (its global bypass), for all outputs. It must run as a service.",
        "off": "Nothing.",
    }
)
"""
The actions of a button that are a word; `mode:<id>`, `toggle:<state>`, `{ launch = [...] }` and `{ run = [...] }` come
on top.
"""
EASYEFFECTS_TOGGLE: tuple[str, ...] = (
    "sh",
    "-c",
    "pgrep -x easyeffects >/dev/null || { echo 'EasyEffects does not run (easyeffects --service-mode)' >&2; exit 1; }; "
    "exec easyeffects --bypass-toggle",
)
"""
What `easyeffects` as an action runs. EasyEffects starts itself when none runs (and a `-b 3` then waits for ever), so
the program looks first.
"""
EASYEFFECTS_STATE: tuple[str, ...] = (
    "sh",
    "-c",
    'pgrep -x easyeffects >/dev/null && [ "$(easyeffects -b 3)" = 2 ] && echo on || echo off',
)
"""
What `easyeffects` as an LED polls: `easyeffects -b 3` prints 2 while the effects are on, 1 while they are bypassed.
"""
EASYEFFECTS_EVERY = 2.0
"""Seconds between the polls of `easyeffects` as an LED."""
PATTERN_ACTIONS = re.compile(r"(mode|toggle):[a-z0-9_]+")
"""The actions that name a mode or a state."""
WHILE_HELD = frozenset({"talk", "mute_others", "homeassistant"})
"""Actions that last while the button is held (and end when it is let go), rather than happening once."""
SLOT_ACTIONS = frozenset({"cycle_modes"})
"""Actions of the slots (with `mode:` and `toggle:`): they need `[slots]`."""

LEDS = Meanings(
    {
        **INDICATORS.meanings,
        "press": "Shows what a press does: lit while the device is the default (`default`), for every profile but the "
        "first (`profile`), while the application runs (`launch`), while the mode or state is on, while the "
        "button is held (`talk`, `mute_others`).",
        "shown": "Lit while the strip shows another device than the default one (after `next`).",
        "homeassistant": "Home Assistant sets it: a select of its own. Needs `[mqtt]`.",
        "easyeffects": "Lit while EasyEffects is on (not bypassed). Dark while it is off or does not run.",
    }
)
"""What the LED of a button can show: an indicator, what its press or `next` does, or Home Assistant."""
LedShows = Literal["off", "recording", "playing", "default", "muted", "press", "shown"]
LedWord = Literal[LedShows, "homeassistant", "easyeffects"]
"""What the LED of a button can show as a word: `LedShows`, `homeassistant` or `easyeffects`."""
LedPart = Annotated[
    Annotated[Annotated[LedWord, LEDS], Tag(TEXT)]
    | Annotated[WatchBinding, Tag(TABLE)]
    | Annotated[EntityBinding, Tag(ENTITY)],
    WORD_OR_TABLE,
]
"""
What the LED of a button shows: a word, a program of your own that watches or polls it (`{ watch = [...] }`,
`{ poll = [...] }`), or an entity of Home Assistant (`{ entity = "..." }`).
"""


def _an_action(value: object) -> object:
    if value == "easyeffects":
        return {"run": EASYEFFECTS_TOGGLE}
    if isinstance(value, str) and value not in ACTIONS.meanings and not PATTERN_ACTIONS.fullmatch(value):
        raise ValueError(
            f"{value} is no action ({', '.join(ACTIONS.meanings)}, mode:<id>, toggle:<state>, {{ launch = [...] }}, "
            '{ run = [...] }, or { service = "..." })'
        )
    return value


class LaunchAction(Model):
    """A program a button starts, as in `[controls]`."""

    launch: Command
    """The program and its arguments."""
    launch_when_running: bool = Field(default=False, description=LAUNCH_WHEN_RUNNING_HELP)


def _kind_of_action(value: object) -> str:
    if isinstance(value, LaunchAction) or (isinstance(value, Mapping) and "launch" in value):
        return "~launch"
    if isinstance(value, ServiceAction) or (isinstance(value, Mapping) and "service" in value):
        return SERVICE_TAG
    return "~run" if isinstance(value, Mapping | BaseModel) else TEXT


SERVICE_TAG = "~service"
"""The tag of an action that calls a service of Home Assistant (`{ service = "..." }`)."""
ActionValue = (
    Annotated[str, Tag(TEXT)]
    | Annotated[LaunchAction, Tag("~launch")]
    | Annotated[RunAction, Tag("~run")]
    | Annotated[ServiceAction, Tag(SERVICE_TAG)]
)
Action = Annotated[ActionValue, Discriminator(_kind_of_action), BeforeValidator(_an_action)]
"""
An action of a button: a word of `ACTIONS`, `mode:<id>`, `toggle:<state>`, a program to start (`launch`), a
program of your own to run (`run`), or a service of Home Assistant to call (`service`).
"""


def describe_action(action: str | LaunchAction | RunAction | ServiceAction) -> str:
    """An action for people: the word, the program a launch starts, the one it runs, or the service it calls."""
    match action:
        case LaunchAction():
            return f"launch {' '.join(action.launch)}"
        case RunAction() | ServiceAction():
            return describe_part(action)
        case _:
            return action


class ButtonConfig(Model):
    """What a button does: a press, a hold, and what its LED shows. Unset, each does what the channel type does."""

    press: Annotated[Action, ACTIONS] | None = None
    """What a press does. An action that lasts while held (`talk`, `mute_others`) needs no `hold`."""
    hold: Annotated[Action, ACTIONS] | None = None
    """What holding it for longer than half a second does; then a press acts when the button is let go."""
    led: LedPart | None = None
    """
    What its LED shows. A `watch` or a `poll` lights it with each line `on`, `1`, `true` or `yes`, and flashes it on
    `flash`. An entity lights it while it is `on`, `open`, `playing` or `home`.
    """

    @field_validator("led", mode="before")
    @classmethod
    def _easyeffects_led(cls, value: object) -> object:
        # `easyeffects` is a poll of the state of EasyEffects
        return {"poll": EASYEFFECTS_STATE, "every": EASYEFFECTS_EVERY} if value == "easyeffects" else value


def table_of(name: str, value: object) -> object:
    """
    The table of a button for a value in the file: `select = true`/`false` stands for what Select does on the type
    or nothing, an indicator (`rec = "playing"`) for the LED; a table is itself.
    """
    if isinstance(value, bool) and name == "select":
        return {} if value else {"press": "off"}
    if isinstance(value, str):
        return {"led": value}
    return value


def _shorthand(name: str) -> BeforeValidator:
    # the JSON Schema of the file (`config.json_schema`) takes the short forms too
    written = bool | LedWord | ButtonConfig if name == "select" else LedWord | ButtonConfig
    return BeforeValidator(lambda value: table_of(name, value), json_schema_input_type=written)


SelectButton = Annotated[ButtonConfig, _shorthand("select")]
RecButton = Annotated[ButtonConfig, _shorthand("rec")]
SoloButton = Annotated[ButtonConfig, _shorthand("solo")]
MuteButton = Annotated[ButtonConfig, _shorthand("mute")]
"""Mute of a `custom` channel, a button like the others there."""


@dataclass(frozen=True)
class ButtonSetup:
    """What a button does, with the defaults of the strip filled in: "off" for nothing."""

    press: Action = "off"
    hold: Action = "off"
    led: LedWord | WatchBinding | EntityBinding = "off"

    @property
    def acts(self) -> bool:
        return self.press != "off" or self.hold != "off"


def default_setup(
    name: ButtonName, strip_type: str, devices: bool = False, profiles: bool = False, launch: bool = False
) -> ButtonSetup:
    """
    What a button does without its table, on a strip of the type: Select makes the device the default (with `device`
    or `choices`: `devices`) or starts `launch`, Rec switches `profiles`, the LED of Rec shows a recording.
    """
    match name:
        case "select" if strip_type in ("output", "input") and devices:
            return ButtonSetup("default", led="press")
        case "select" if launch:
            return ButtonSetup("launch", led="press")
        case "rec" if profiles:
            return ButtonSetup("profile", led="press")
        case "rec":
            return ButtonSetup(led="recording")
        case _:
            return ButtonSetup()


def resolved(button: ButtonConfig, default: ButtonSetup) -> ButtonSetup:
    """The setup of a button: what its table says, the rest from `default`."""
    return ButtonSetup(
        default.press if button.press is None else button.press,
        default.hold if button.hold is None else button.hold,
        default.led if button.led is None else button.led,
    )


def indicator(led: LedWord | WatchBinding | EntityBinding) -> Indicator | None:
    """The indicator an LED shows, None for `press`, `shown`, and a binding (`homeassistant`, a watch, an entity)."""
    match led:
        case "press" | "shown" | "homeassistant" | "easyeffects" | WatchBinding() | EntityBinding():
            return None
        case _:
            return led
