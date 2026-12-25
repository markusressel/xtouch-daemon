"""
The options of the configuration as the editor sees them, read from the pydantic models: their kind of value, choices
and what each of them means, bounds, defaults and help. Forms built from these show a new option without changes to
the GUI.
"""

import dataclasses
import types
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, TypeAliasType, Union, get_args, get_origin

import annotated_types
from pydantic import BaseModel, SecretStr
from pydantic.fields import FieldInfo
from pydantic_core import PydanticUndefined

from xtouch_daemon.config.base import Meanings, Placeholders, ShownWith
from xtouch_daemon.config.bindings import (
    HOME_ASSISTANT,
    VALUE_PARTS,
    EasyEffectsBinding,
    EntityBinding,
    ServiceData,
    ValueBinding,
    WatchBinding,
)
from xtouch_daemon.config.buttons import ACTIONS, ActionValue, ButtonConfig
from xtouch_daemon.config.model import Config
from xtouch_daemon.config.names import Presets
from xtouch_daemon.config.presets import Kind as PresetKind
from xtouch_daemon.config.strips import CUSTOM_ACTIONS, CUSTOM_LEDS, STRIP_MODELS
from xtouch_daemon.config.values import ENCODERS, SPLIT_COMMAND, ColorName
from xtouch_daemon.slots.model import CONTROL_BUTTONS, CONTROL_PARTS, ButtonClaim, ChannelControl, ControlsConfig


class Kind(StrEnum):
    TEXT = "text"
    INTEGER = "integer"
    NUMBER = "number"
    SWITCH = "switch"
    CHOICE = "choice"
    COLOR = "color"
    LIST = "list"
    """A list of texts."""
    COMMAND = "command"
    """A program and its arguments (`Command`), typed as one line as in a shell: `notify-send 'Volume {value}'`."""
    SECRET = "secret"
    """A text that is not shown, e.g. a password."""
    PATH = "path"
    """The path of a file."""
    DATA = "data"
    """A table of data for a service of Home Assistant, typed as an inline table: `{ brightness_pct = 50 }`."""
    MAPPING = "mapping"
    """
    A table of names and numbers (`dict[str, float]`), e.g. the decibels of each output in `[boost]`: a row per name.
    `minimum` and `maximum` bound the numbers.
    """
    NUMBERS = "numbers"
    """Some of the whole numbers from `minimum` to `maximum`, e.g. faders."""
    TABLES = "tables"
    """A list of tables with texts (`Option.columns`), e.g. the profiles of a strip."""
    BUTTON = "button"
    """What a button does (`ButtonConfig`): a table of its press, hold and LED (`Option.columns`)."""
    ACTION = "action"
    """
    An action of a button: a word of its choices, `mode:<id>`, `toggle:<state>`, or a table with `launch` or `run`.
    """
    BINDING = "binding"
    """
    A part of a strip that can be bound (docs/development/design/bindings.md): its words (`Option.base`: a choice, a
    switch or a color, or none), `homeassistant` (`Option.home_assistant`), or a table of programs of your own
    (`Option.columns`: e.g. `set`, `watch`, `min`, `max`).
    """
    CLAIM = "claim"
    """
    A button of `[controls]` (`ButtonControl`): what a press does (`ACTION`), what its LED shows (`BINDING`), or both
    (`Option.columns`). Unlike `BUTTON`, a text alone is the press, and the parts it leaves unset stay with what the
    slot shows.
    """


@dataclass(frozen=True)
class Option:
    """One option of a section or a strip."""

    name: str
    kind: Kind
    help: str
    default: Any
    """The value without the option, None for a required option or one that is unset by default."""
    required: bool
    choices: tuple[str, ...] = ()
    minimum: float | None = None
    maximum: float | None = None
    max_length: int | None = None
    """The most characters of a text."""
    columns: tuple[Option, ...] = ()
    """The options of each table of `TABLES`."""
    meanings: tuple[tuple[str, str], ...] = ()
    """What the choices mean (`Meanings` of the option), as pairs of the value and its meaning."""
    presets: PresetKind | None = None
    """For a list of names that may have presets (`@browsers`): what its names are matched against."""
    base: Kind | None = None
    """
    For `BINDING`: the kind of field of its words (`CHOICE`, `SWITCH` or `COLOR`), None for a part that has no words
    but `homeassistant` (it is a binding or nothing).
    """
    home_assistant: bool = False
    """For `BINDING`: whether the part can belong to Home Assistant (`"homeassistant"`)."""
    binding: str = ""
    """For `BINDING`: what a table of it is (the docstring of its model), e.g. "A value that programs ... set"."""
    channel: bool = False
    """For `BINDING` of `[controls]`: whether the part can set the value of a `custom` channel (`{ channel = ... }`)."""
    entity: type[BaseModel] | None = None
    """
    For `BINDING`: the model of its tables with an entity of Home Assistant (`{ entity = ... }`, e.g.
    `EntityLevelBinding`), None for a part that takes none.
    """
    placeholders: tuple[str, ...] = ()
    """For `COMMAND`: the placeholders it may use (`Placeholders`), e.g. `value` and `target`."""
    shown_with: tuple[str, str] | None = None
    """
    The option of the same section and its value while which this one matters (`ShownWith`), e.g. `("startup",
    "sweep")`; None for one that always does.
    """
    signed: bool = False
    """
    For a `NUMBER` of a binding (`min`, `step`, ...): a number of your own, of any sign and size (e.g. a brightness
    from 0.1 to 1), rather than one of the daemon from its minimum on.
    """

    @property
    def title(self) -> str:
        """
        The name for people, e.g. "Max volume" for `max_volume`; without the option and the value it is shown with,
        e.g. "Delay" for `startup_sweep_delay`.
        """
        name = self.name
        if self.shown_with is not None:
            name = name.removeprefix("_".join(self.shown_with) + "_")
        return name.replace("_", " ").capitalize()

    def shown(self, values: Mapping[str, Any]) -> bool:
        """Whether the option matters with the values of the options of its section (`values`, by name)."""
        if self.shown_with is None:
            return True
        option, value = self.shown_with
        return values.get(option) == value

    def meaning(self, value: object) -> str:
        """What a choice means, "" for a value without a meaning (or that is no choice)."""
        return next((meaning for choice, meaning in self.meanings if choice == value), "")

    @property
    def default_text(self) -> str:
        """The default for people, e.g. "on" or "speech-dispatcher"; "" without one (the help says what happens)."""
        if self.required or self.default in (None, ()):
            return ""
        return describe(self.default)


def describe(value: object) -> str:
    """A value for people: "on"/"off" for switches, lists joined, "not set" for None."""
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, tuple | list):
        return ", ".join(map(str, value)) or "none"
    return "not set" if value is None else str(value)


def chips_of(value: Any) -> list[str]:
    """The items a list shows as chips: a string (a list written as one item) is one."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value]


def _unwrap(annotation: Any) -> tuple[Any, list[Any]]:
    """The type of an annotation without `None` and `Annotated`, and the constraints that came with them."""
    constraints: list[Any] = []
    while annotation != ActionValue:
        if isinstance(annotation, TypeAliasType):
            annotation = annotation.__value__
        elif get_origin(annotation) in (Union, types.UnionType):
            (annotation,) = [arg for arg in get_args(annotation) if arg is not type(None)]
        elif get_origin(annotation) is Annotated:
            annotation, *metadata = get_args(annotation)
            for item in metadata:
                constraints.extend(item.metadata if isinstance(item, FieldInfo) else [item])
        else:
            break
    return annotation, constraints


def _branches(annotation: Any, constraints: tuple[Any, ...] = ()) -> list[tuple[Any, tuple[Any, ...]]]:
    """The types a union (of `Annotated` ones) takes, each with the constraints that came with it."""
    if isinstance(annotation, TypeAliasType):
        return _branches(annotation.__value__, constraints)
    if get_origin(annotation) is Annotated:
        inner, *metadata = get_args(annotation)
        found = [item for each in metadata for item in (each.metadata if isinstance(each, FieldInfo) else [each])]
        return _branches(inner, (*constraints, *found))
    if get_origin(annotation) in (Union, types.UnionType):
        return [branch for arg in get_args(annotation) for branch in _branches(arg, constraints)]
    return [(annotation, constraints)]


def _is_binding(annotation: Any) -> bool:
    return isinstance(annotation, type) and issubclass(annotation, ValueBinding | WatchBinding)


def _is_entity(annotation: Any) -> bool:
    return isinstance(annotation, type) and issubclass(annotation, EntityBinding)


def _binding(
    annotation: Any,
) -> tuple[type[BaseModel], list[tuple[Any, tuple[Any, ...]]], type[BaseModel] | None] | None:
    """
    For a part that can be bound: the model of its tables, its words with their constraints, and the model of its
    tables with an entity (None for none); else None.
    """
    branches = [branch for branch in _branches(annotation) if branch[0] is not type(None)]
    models = [kind for kind, _ in branches if _is_binding(kind)]
    if not models:
        return None
    entities = [kind for kind, _ in branches if _is_entity(kind)]
    # EasyEffects is a text of the list of a button (`forms.buttons`), no word
    words = [
        branch
        for branch in branches
        if not _is_binding(branch[0]) and not _is_entity(branch[0]) and branch[0] is not EasyEffectsBinding
    ]
    return models[0], words, entities[0] if entities else None


def _table_model(annotation: Any) -> type[BaseModel] | None:
    """The model of the tables of `tuple[SomeModel, ...]`."""
    if get_origin(annotation) is tuple:
        item = get_args(annotation)[0]
        if isinstance(item, type) and issubclass(item, BaseModel):
            return item
    return None


def _kind(annotation: Any) -> Kind:
    if _table_model(annotation) is not None:
        return Kind.TABLES
    if annotation is ButtonConfig:
        return Kind.BUTTON
    if annotation == ActionValue:
        return Kind.ACTION
    if annotation == ColorName:
        return Kind.COLOR
    if get_origin(annotation) is Literal:
        return Kind.CHOICE
    if annotation == tuple[str, ...] or _listed_words(annotation):
        return Kind.LIST
    if get_origin(annotation) is dict and _unwrap(get_args(annotation)[1])[0] in (int, float):
        # names and their numbers, e.g. the boosts by device
        return Kind.MAPPING
    if annotation == ServiceData or get_origin(annotation) is dict:
        # a table typed as an inline table of TOML: the data of a service
        return Kind.DATA
    if get_origin(annotation) is tuple and _unwrap(get_args(annotation)[0])[0] is int:
        return Kind.NUMBERS
    kinds = {
        bool: Kind.SWITCH,
        int: Kind.INTEGER,
        float: Kind.NUMBER,
        str: Kind.TEXT,
        SecretStr: Kind.SECRET,
        Path: Kind.PATH,
    }
    if annotation not in kinds:
        raise TypeError(f"the editor has no form field for options of type {annotation}")
    return kinds[annotation]


def _listed_words(annotation: Any) -> tuple[str, ...]:
    """The words of a list of them (`tuple[Literal[...], ...]`, e.g. `loudness_profiles`); none for another type."""
    if get_origin(annotation) is tuple and get_origin(word := get_args(annotation)[0]) is Literal:
        return get_args(word)
    return ()


def option(name: str, field: FieldInfo) -> Option:
    if (binding := _binding(field.annotation)) is not None:
        return _binding_option(name, field, *binding)
    annotation, constraints = _unwrap(field.annotation)
    constraints += field.metadata
    kind = _kind(annotation)
    if kind == Kind.NUMBERS:
        # the bounds of each number
        constraints += _unwrap(get_args(annotation)[0])[1]
    if kind == Kind.MAPPING:
        # the bounds of the numbers of the names
        constraints += _unwrap(get_args(annotation)[1])[1]
    if kind == Kind.LIST and any(constraint is SPLIT_COMMAND for constraint in constraints):
        kind = Kind.COMMAND
    bounds = _bounds(constraints, kind)
    default = None if field.default is PydanticUndefined or kind == Kind.BUTTON else field.default
    columns = options(ButtonConfig) if kind == Kind.BUTTON else ()
    return Option(
        name=name,
        kind=kind,
        help=field.description or "",
        default=default,
        required=field.is_required(),
        choices=get_args(annotation) if kind in (Kind.CHOICE, Kind.COLOR) else _listed_words(annotation),
        columns=options(table) if (table := _table_model(annotation)) is not None else columns,
        **bounds,
    )


def _bounds(constraints: list[Any], kind: Kind) -> dict[str, Any]:
    """What the constraints of an option say: what its choices mean, its presets, its bounds, its longest text."""
    bounds: dict[str, Any] = {}
    for constraint in constraints:
        match constraint:
            case Meanings(meanings=meanings):
                # several of them (of the words of a part) add up
                bounds["meanings"] = tuple((dict(bounds.get("meanings", ())) | dict(meanings)).items())
            case Presets(kind=preset_kind):
                bounds["presets"] = preset_kind
            case ShownWith(option=other, value=value):
                bounds["shown_with"] = (other, value)
            case Placeholders(names=names):
                bounds["placeholders"] = names
            case annotated_types.Ge(ge=value):
                bounds["minimum"] = value
            case annotated_types.Le(le=value):
                bounds["maximum"] = value
            case annotated_types.MaxLen(max_length=value) if kind == Kind.TEXT:
                bounds["max_length"] = value
            case _:
                # the remaining ones are checked by validation only, e.g. the pattern of a label
                pass
    return bounds


def _words(annotation: Any) -> tuple[Any, ...]:
    """The values of a `Literal` (of `Literal`s), `(True, False)` for `bool`."""
    if annotation is bool:
        return (True, False)
    return tuple(word for arg in get_args(annotation) for word in (_words(arg) if get_origin(arg) else (arg,)))


def _binding_option(
    name: str,
    field: FieldInfo,
    model: type[BaseModel],
    words: list[tuple[Any, tuple[Any, ...]]],
    entity: type[BaseModel] | None = None,
) -> Option:
    """
    A part that can be bound: its words without `homeassistant` are a switch (`bool`), colors or a choice (a choice
    keeps `homeassistant` among its words, as it was before bindings); the columns are the options of its tables.
    """
    values = [word for kind, _ in words for word in _words(kind)]
    others = tuple(word for word in values if word != HOME_ASSISTANT)
    base: Kind | None
    if True in others:
        base, choices = Kind.SWITCH, ()
    elif others and set(others) <= set(get_args(ColorName)):
        base, choices = Kind.COLOR, others
    elif others:
        base, choices = Kind.CHOICE, tuple(values)
    else:
        base, choices = None, ()
    constraints = [item for _, found in words for item in found] + list(field.metadata)
    channel = any(kind is ChannelControl for kind, _ in words)
    return Option(
        name=name,
        kind=Kind.BINDING,
        help=field.description or "",
        default=None if field.default is PydanticUndefined else field.default,
        required=field.is_required(),
        choices=choices,
        columns=tuple(
            dataclasses.replace(column, signed=True) if column.kind == Kind.NUMBER else column
            for column in options(model)
            # a fader has no push, only the encoder
            if not (name == "fader" and column.name == "push")
        ),
        base=base,
        home_assistant=HOME_ASSISTANT in values,
        binding=" ".join((model.__doc__ or "").split()),
        channel=channel,
        entity=entity,
        **_bounds(constraints, Kind.BINDING),
    )


def options(model: type[BaseModel], skip: tuple[str, ...] = ()) -> tuple[Option, ...]:
    """The options of a model in the order it declares them."""
    # an option named like a word of Python has an alias (`from_` is `from`)
    return tuple(option(field.alias or name, field) for name, field in model.model_fields.items() if name not in skip)


@dataclass(frozen=True)
class Section:
    """A section of the configuration with options of its own, like `[behavior]`, or `[loudness.music]` in another."""

    name: str
    """Its name, with dots in another section: `loudness.music`."""
    model: type[BaseModel]
    optional: bool
    """Whether the section may be missing (`[mqtt]`), rather than having defaults for all its options."""
    help: str

    @property
    def path(self) -> tuple[str, ...]:
        """Where it is in the document: `("loudness", "music")`."""
        return tuple(self.name.split("."))


def _model_of(field: FieldInfo) -> type[BaseModel] | None:
    annotation, _ = _unwrap(field.annotation)
    return annotation if isinstance(annotation, type) and issubclass(annotation, BaseModel) else None


def sections() -> tuple[Section, ...]:
    """
    The sections of the configuration with options of their own, in the order `Config` declares them. A section whose
    options are all sections (`[loudness]`) is its sections instead (`[loudness.music]`, ...).
    """
    result: list[Section] = []
    for name, field in Config.model_fields.items():
        model = _model_of(field)
        if model is None:
            continue
        inner = {key: _model_of(each) for key, each in model.model_fields.items()}
        if inner and all(each is not None for each in inner.values()):
            for key, each in inner.items():
                assert each is not None
                result.append(Section(f"{name}.{key}", each, False, " ".join((each.__doc__ or "").split())))
            continue
        optional = type(None) in get_args(field.annotation)
        result.append(Section(name, model, optional, " ".join((model.__doc__ or "").split())))
    return tuple(result)


SECTIONS: dict[str, Section] = {section.name: section for section in sections()}
"""The sections with options of their own (`[device]`, `[behavior]`, `[mqtt]`), edited option by option."""

RESTART_SECTIONS: dict[str, str | None] = {"mqtt": None}
"""
The sections a reload does not take, with the one option of them that matters (None: all of them): the daemon keeps
its configuration on a new `[mqtt]`. Another `[device] name` or `virtual` it takes: it switches to that device.
"""


def strip_models() -> dict[str, type[BaseModel]]:
    """The model of every strip type, by the value of `type`."""
    return {name: model for model in STRIP_MODELS for name in get_args(model.model_fields["type"].annotation)}


STRIP_OPTION_ORDER = (
    # what the strip controls
    "device",
    "choices",
    "shared_mute",
    "match",
    "loudness",
    "loudness_profile",
    "loudness_profiles",
    "profiles",
    "person",
    # what a custom channel controls, and what the mixer says it is
    "description",
    "targets",
    "together",
    "present",
    # then the parts of the strip from the top of the device to the bottom: the encoder with its ring, the LCD, the
    # meter, the buttons, the fader
    "encoder",
    "label",
    "long_label",
    "lcd",
    "color",
    "talking_color",
    "lit_when_idle",
    "meter",
    "meter_point",
    "rec",
    "solo",
    "mute_led",
    "mute",
    "select",
    "launch",
    "launch_when_running",
    "fader",
    "min_volume",
    "max_volume",
)
"""
The order of the options of a strip in the GUI: what it controls first, then as the device shows the parts of a strip,
from the top down. Not the order of the models, which is that of the configuration file.
"""


def strip_options(strip_type: str) -> tuple[Option, ...]:
    """
    The options of a strip of the type, without `type` itself, and only the encoders it has, in the order of
    `STRIP_OPTION_ORDER`. The buttons of a `custom` channel offer only what they can do there.
    """
    return tuple(
        sorted(
            (_of_type(option, strip_type) for option in options(strip_models()[strip_type], skip=("type",))),
            key=lambda option: STRIP_OPTION_ORDER.index(option.name),
        )
    )


def _of_type(option: Option, strip_type: str) -> Option:
    if option.name == "encoder" and strip_type in ENCODERS:
        return dataclasses.replace(option, choices=ENCODERS[strip_type])
    if option.kind == Kind.BUTTON and strip_type == "custom":
        allowed = {"press": CUSTOM_ACTIONS, "hold": CUSTOM_ACTIONS, "led": CUSTOM_LEDS}
        columns = tuple(
            dataclasses.replace(
                column,
                choices=tuple(choice for choice in column.choices if choice in allowed[column.name]),
                meanings=tuple(meaning for meaning in column.meanings if meaning[0] in allowed[column.name]),
            )
            for column in option.columns
        )
        return dataclasses.replace(option, columns=columns)
    return option


def look_options(strip_type: str, allowed: frozenset[str]) -> tuple[Option, ...]:
    """
    The options of a strip of the type that a place or a built-in pool takes (`allowed`, see
    `slots.model.place_options()`), none of them required: the encoder without `homeassistant`, which is a control of
    the slot (`[controls]`). A part that can be bound takes its words only there: bindings belong to the channel.
    """
    return tuple(
        dataclasses.replace(
            words,
            required=False,
            # the LEDs of the buttons take their words only too
            columns=tuple(map(_words_only, words.columns)) if words.kind == Kind.BUTTON else words.columns,
        )
        for option in strip_options(strip_type)
        if option.name in allowed and (option.kind != Kind.BINDING or option.base is not None)
        for words in (_words_only(option),)
    )


def _words_only(option: Option) -> Option:
    """An option without `homeassistant`; a part that can be bound as the field of its words."""
    option = dataclasses.replace(
        option,
        choices=tuple(choice for choice in option.choices if choice != HOME_ASSISTANT),
        meanings=tuple((value, meaning) for value, meaning in option.meanings if value != HOME_ASSISTANT),
    )
    if option.kind != Kind.BINDING or option.base is None:
        return option
    return dataclasses.replace(option, kind=option.base, base=None, columns=(), home_assistant=False, binding="")


CLAIM_ACTIONS = ("homeassistant", "cycle_modes", "next")
"""The actions of a button of `[controls]` that are a word; `mode:<id>` and `toggle:<state>` come on top."""
CLAIM_MEANINGS = {
    "next": "The slot shows the next application: of its pool of your own, else of `apps` and `auto`. As a turn of "
    "`pick`."
}
"""What an action of `[controls]` does where that differs from a button of a channel."""


def controls_options() -> tuple[Option, ...]:
    """
    The options of an entry of `[controls]`, in the order of `CONTROL_PARTS`, then `when` and `id`. A fader or an
    encoder is a part that can be bound (or set a `custom` channel), a button a `CLAIM`, the rest as on a strip.
    """
    fields = ControlsConfig.model_fields
    found: dict[str, Option] = {}
    for name in CONTROL_PARTS:
        field = fields[name]
        if name in CONTROL_BUTTONS:
            found[name] = Option(
                name=name,
                kind=Kind.CLAIM,
                help=field.description or "",
                default=None,
                required=False,
                columns=_claim_columns(),
            )
            continue
        part = option(name, field)
        if name in ("fader", "encoder"):
            # what `homeassistant` does there, as on a `custom` channel
            part = dataclasses.replace(part, meanings=tuple(VALUE_PARTS.meanings.items()))
        found[name] = part
    return (*found.values(), option("when", fields["when"]), option("id", fields["id"]))


def _claim_columns() -> tuple[Option, ...]:
    """The press and the LED of a button of `[controls]`."""
    claim = ButtonClaim.model_fields
    press = Option(
        name="press",
        kind=Kind.ACTION,
        help=claim["press"].description or "",
        default=None,
        required=False,
        choices=CLAIM_ACTIONS,
        meanings=tuple((action, CLAIM_MEANINGS.get(action, ACTIONS.meanings[action])) for action in CLAIM_ACTIONS),
    )
    return press, option("led", claim["led"])
