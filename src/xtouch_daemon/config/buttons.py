"""
What the buttons Select, Rec and Solo of a strip do (see docs/development/design/channel-form.md): a table each with
what a press does, what a hold does (longer than HOLD_TIME) and what its LED shows. `select = true`/`false` and
`rec = "recording"` (an indicator) are shorthands: the first sets `press`, the second `led`.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, BeforeValidator, Discriminator, Field, Tag, WithJsonSchema

from xtouch_daemon.config.base import Meanings, Model
from xtouch_daemon.config.bindings import (
    EASYEFFECTS,
    ENTITY,
    TABLE,
    TEXT,
    WORD_TABLE_OR_EASYEFFECTS,
    EasyEffectsBinding,
    EntityBinding,
    LineBinding,
    RunAction,
    ServiceAction,
    WatchBinding,
    describe_part,
)
from xtouch_daemon.config.values import INDICATORS, LAUNCH_WHEN_RUNNING_HELP, Command, Indicator

BUTTON_LABEL_LENGTH = 24
"""The most characters of the `label` of a button: a button of the mixer, not an LCD."""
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
        "loudness": "Switches the even loudness of the channel off and on. Turned on, the LCD shows its profile. Needs "
        "`loudness`.",
        "loudness_profile": "Switches the even loudness of the channel to its next profile of `loudness_profiles`. "
        "Needs `loudness`.",
        "off": "Nothing.",
    }
)
"""
The actions of a button that are a word; `mode:<id>`, `toggle:<state>`, `{ launch = [...] }` and `{ run = [...] }` come
on top.
"""
PATTERN_ACTIONS = re.compile(r"(mode|toggle):[a-z0-9_]+|choose:[^,]+(,[^,]+)*")
"""The actions that name a mode or a state, or choices (`choose:Phones,Speaker`)."""
CHOOSE = "choose:"
"""
The action that switches to a choice (`choose:Speaker`), or steps through some of them (`choose:Phones,Speaker`), as
`xtouch-daemon channel ... choose` does.
"""
CHOICE_LED = "choice:"
"""The LED that is lit while the strip shows one of the choices it names (`choice:Speaker`)."""


def choice_names(value: str) -> tuple[str, ...]:
    """The choices `choose:` or `choice:` names, e.g. `("Phones", "Speaker")`."""
    return tuple(name.strip() for name in value.partition(":")[2].split(","))


WHILE_HELD = frozenset({"talk", "mute_others", "homeassistant"})
"""Actions that last while the button is held (and end when it is let go), rather than happening once."""

LEDS = Meanings(
    {
        **INDICATORS.meanings,
        "press": "Shows what a press does: lit while the device is the default (`default`), for every profile but the "
        "first (`profile`), while the application runs (`launch`), while the mode or state is on, while the "
        "button is held (`talk`, `mute_others`), while the even loudness is on (`loudness`), for a moment after a "
        "press of `loudness_profile`, while what it switches in EasyEffects is on.",
        "shown": "Lit while the strip shows another device than the default one (after `next`).",
        "homeassistant": "Home Assistant sets it: a select of its own. Needs `[mqtt]`.",
    }
)
"""What the LED of a button can show: an indicator, what its press or `next` does, or Home Assistant."""
LedShows = Literal["off", "recording", "playing", "default", "muted", "press", "shown"]
LedWord = Literal[LedShows, "homeassistant"]
"""What the LED of a button can show as a word: `LedShows`, or `homeassistant`."""
ChoiceLed = Annotated[str, Field(pattern=r"^choice:[^,]+(,[^,]+)*$")]
"""The LED lit while the strip shows one of the choices it names, e.g. `choice:Speaker`."""
LedPart = Annotated[
    Annotated[Annotated[LedWord, LEDS] | ChoiceLed, Tag(TEXT)]
    | Annotated[WatchBinding, Tag(TABLE)]
    | Annotated[EntityBinding, Tag(ENTITY)]
    | Annotated[EasyEffectsBinding, Tag(EASYEFFECTS)],
    WORD_TABLE_OR_EASYEFFECTS,
]
"""
What the LED of a button shows: a word, a program of your own that watches or polls it (`{ watch = [...] }`,
`{ poll = [...] }`), an entity of Home Assistant (`{ entity = "..." }`), or EasyEffects (`{ easyeffects = "..." }`).
"""


def _an_action(value: object) -> object:
    if isinstance(value, str) and value not in ACTIONS.meanings and not PATTERN_ACTIONS.fullmatch(value):
        raise ValueError(
            f"{value} is no action ({', '.join(ACTIONS.meanings)}, mode:<id>, toggle:<state>, choose:<choices>, "
            "{ launch = [...] }, "
            '{ run = [...] }, { service = "..." }, or { easyeffects = "..." })'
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
    if isinstance(value, EasyEffectsBinding) or (isinstance(value, Mapping) and "easyeffects" in value):
        return EASYEFFECTS
    return "~run" if isinstance(value, Mapping | BaseModel) else TEXT


SERVICE_TAG = "~service"
"""The tag of an action that calls a service of Home Assistant (`{ service = "..." }`)."""
ACTION_WORDS_SCHEMA = {
    "anyOf": [
        {"enum": list(ACTIONS.meanings)},
        {"pattern": f"^({PATTERN_ACTIONS.pattern})$", "description": "mode:<id>, toggle:<state> or choose:<choices>"},
    ],
    "type": "string",
}
"""The JSON Schema of an action that is a word: editors complete the words, and check `mode:`, `toggle:`, `choose:`."""
ActionValue = (
    Annotated[str, Tag(TEXT), WithJsonSchema(ACTION_WORDS_SCHEMA)]
    | Annotated[LaunchAction, Tag("~launch")]
    | Annotated[RunAction, Tag("~run")]
    | Annotated[ServiceAction, Tag(SERVICE_TAG)]
    | Annotated[EasyEffectsBinding, Tag(EASYEFFECTS)]
)
Action = Annotated[ActionValue, Discriminator(_kind_of_action), BeforeValidator(_an_action)]
"""
An action of a button: a word of `ACTIONS`, `mode:<id>`, `toggle:<state>`, a program to start (`launch`), a
program of your own to run (`run`), a service of Home Assistant to call (`service`), or a switch or preset of
EasyEffects (`easyeffects`).
"""


def describe_action(action: str | LaunchAction | RunAction | ServiceAction | EasyEffectsBinding) -> str:
    """An action for people: the word, the program a launch starts, the one it runs, or the service it calls."""
    match action:
        case LaunchAction():
            return f"launch {' '.join(action.launch)}"
        case RunAction() | ServiceAction() | EasyEffectsBinding():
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
    label: Annotated[str, Field(max_length=BUTTON_LABEL_LENGTH)] | None = None
    """
    The name of what the button does, in the mixer and in the tooltip of the virtual device. Without it, the mixer
    shows the name printed on the button. E.g. `Black`.
    """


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
    led: LedWord | str | LineBinding = "off"
    """A word of `LEDS`, `choice:<choices>`, or a binding."""
    label: str | None = None
    """The name of what it does (`ButtonConfig.label`), None for none."""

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
    """
    The setup of a button: what its table says, the rest from `default`. The LED of a press that switches EasyEffects
    shows what it switches.
    """
    press = default.press if button.press is None else button.press
    led = default.led if button.led is None else button.led
    if led == "press" and isinstance(press, EasyEffectsBinding):
        led = press
    return ButtonSetup(press, default.hold if button.hold is None else button.hold, led, button.label)


def indicator(led: LedWord | str | LineBinding) -> Indicator | None:
    """
    The indicator an LED shows, None for `press`, `shown`, `choice:`, and a binding (`homeassistant`, a watch, an
    entity).
    """
    match led:
        case "off" | "recording" | "playing" | "default" | "muted":
            return led
        case _:
            return None
