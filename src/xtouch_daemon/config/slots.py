"""
A configuration of channels, states and slots (the prototype of docs/development/design/slots/index.md) on the
device: the strips each slot can show, built from the channels, pools and the options of the candidates as strips of
today's types and checked when the file is loaded (see `daemon.binder` for how they show).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import TypeAdapter, ValidationError

from xtouch_daemon.config.base import ConfigError, error_message, error_place
from xtouch_daemon.config.bindings import EntityBinding, ServiceAction
from xtouch_daemon.config.buttons import table_of
from xtouch_daemon.config.model import Config
from xtouch_daemon.config.sections import VoipConfig
from xtouch_daemon.config.strip import BaseStripConfig
from xtouch_daemon.config.strips import CustomStripConfig, HomeAssistantStripConfig, StripConfig
from xtouch_daemon.slots.model import APPS, AUTO, DEVICES, MEMBER_OPTIONS, PEOPLE, Scene
from xtouch_daemon.slots.resolver import SLOTS

SECTIONS = ("channel", "pool", "people", "state", "slots", "controls")
"""
The sections of the format of channels, states and slots; a file with one of them is in that format. `[people]` is
`[pool.people]` now: `Scene.of()` says so.
"""
CHANNEL_ONLY = frozenset({"tags", "in_pool", "absent_after", "present_after", "keep_while_visible", "needs_player"})
"""Options of a channel that are about slots, not about its strip."""
POOL_ONLY = MEMBER_OPTIONS
"""Options of a pool that are about its members and slots, not about its strips."""
EMPTY = "-"
BUTTONS = ("select", "rec", "solo", "mute")
"""The buttons of a strip: a layer that sets one sets only the parts of its table it names."""

_STRIP = TypeAdapter[StripConfig](StripConfig)


@dataclass(frozen=True)
class SlotsSetup:
    """The scene of a file, and the strip of every candidate it can show (and of every member of its pools)."""

    scene: Scene
    data: Mapping[str, Any]
    """The sections of the format, as in the file."""
    strips: Mapping[tuple[int, int, str | None], StripConfig]
    """By slot, candidate and channel (None for a pool of applications, and for `-`)."""
    people: Mapping[str, Any] = field(default_factory=dict)
    """The look of the strips of people (the options of `[pool.people]`)."""
    channels: Mapping[str, StripConfig] = field(default_factory=dict)
    """The strip of each channel on its own (its look where a candidate adds none)."""
    entities: Mapping[str, EntityBinding | ServiceAction] = field(default_factory=dict)
    """
    The parts and actions with entities of Home Assistant, by where they are in the file (e.g. `channel.out.meter`):
    with any, the daemon connects to the API of Home Assistant (`[homeassistant]`).
    """

    def device(self, place: StripConfig, name: str, direction: str) -> StripConfig:
        """The strip of a device of `devices` on a place of it: an output or input strip of that device."""
        return _STRIP.validate_python(
            place.model_dump(exclude_unset=True, by_alias=True) | {"type": direction, "device": [name]}
        )

    def person(self, name: str) -> StripConfig:
        """The strip of a person without a channel (checked with a made-up name when the file is loaded)."""
        return _STRIP.validate_python({"type": "voip"} | dict(self.people) | {"person": name})


def over(*layers: Mapping[str, Any]) -> dict[str, Any]:
    """
    The options of a strip from layers, each over the ones before: the type, the look of a pool, the channel, the
    place. A button takes the parts of its table each layer names, so an LED set at a place keeps the channel's press.
    """
    result: dict[str, Any] = {}
    for layer in layers:
        for key, value in layer.items():
            below = table_of(key, result.get(key)) if key in BUTTONS else None
            above = table_of(key, value) if key in BUTTONS else value
            if isinstance(below, Mapping) and isinstance(above, Mapping):
                result[key] = {**below, **above}
            else:
                result[key] = value
    return result


def split(data: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """The sections of today's format, and those of channels, states and slots (None for a file without them)."""
    rest = {key: value for key, value in data.items() if key not in SECTIONS}
    slots = {key: value for key, value in data.items() if key in SECTIONS}
    return rest, slots or None


@dataclass
class _Strips:
    """The strips the candidates make, each checked: the problems of those that are wrong."""

    problems: list[str] = field(default_factory=list)
    strips: dict[tuple[int, int, str | None], StripConfig] = field(default_factory=dict)
    broken: set[str] = field(default_factory=set)
    """The channels whose own strip is wrong: their problems are told once, for the channel."""

    def check(self, where: str, options: Mapping[str, Any]) -> StripConfig | None:
        try:
            return _STRIP.validate_python(dict(options))
        except ValidationError as e:
            for error in e.errors():
                # the first part is the type of the strip
                path = error_place(error["loc"][1:])
                self.problems.append(f"{where}: {path + ': ' if path else ''}{error_message(error)}")
            return None

    def add(self, key: tuple[int, int, str | None], where: str, options: Mapping[str, Any]) -> None:
        if key[2] is not None and key[2] in self.broken:
            # its problems are those of the channel
            return
        strip = self.check(where, options)
        if strip is not None:
            self.strips[key] = strip


def _channel_strip(channel: Mapping[str, Any]) -> dict[str, Any]:
    """The options of the strip of a channel: those of `[channel.*]` but the ones of the channel alone."""
    options = {key: value for key, value in channel.items() if key not in CHANNEL_ONLY}
    if options["type"] == "person":
        options["type"] = "voip"
    return options


def setup(config: Config, data: Mapping[str, Any]) -> Config:
    """
    `config` (today's sections of the file) with the slots of `data`; ConfigError for every problem, also of the
    strips the candidates make.
    """
    scene = Scene.of(data, (config.switching.chord, config.switching.chord_action))
    made = _Strips()
    problems, strips, check, add = made.problems, made.strips, made.check, made.add
    channels: Mapping[str, Mapping[str, Any]] = data.get("channel", {})
    pools: Mapping[str, Mapping[str, Any]] = data.get("pool", {})

    def channel_strip(name: str) -> dict[str, Any]:
        return _channel_strip(channels[name])

    problems += _channel_problems(channels)
    # each channel on its own first: its problems once, not on every slot
    own_strips = {name: check(f"channel.{name}", channel_strip(name)) for name in scene.channels}
    made.broken = {name for name, strip in own_strips.items() if strip is None}
    for slot in SLOTS:
        add((slot, -1, None), f"slots.{slot}", {"type": "empty"})
        for index, candidate in enumerate(scene.stacks[slot]):
            where = f"slots.{slot}[{index}]"
            own = dict(candidate.options)
            if candidate.show is None:
                add((slot, index, None), where, {"type": "empty"})
            elif candidate.show in scene.channels:
                strip = over(channel_strip(candidate.show), own)
                if "label" in own and "long_label" not in own:
                    # the channel's long label names its own label, not the one of the place
                    strip.pop("long_label", None)
                add((slot, index, candidate.show), where, strip)
            else:
                look = {key: value for key, value in pools.get(candidate.show, {}).items() if key not in POOL_ONLY}
                add((slot, index, None), where, _pool_place(candidate.show, scene, look, own))
                # a channel looks and works as the channel, the pool's look only fills in what the channel leaves
                # open (the options of the place are for applications without a channel)
                members, people = _members(candidate.show, scene)
                for member in members:
                    add((slot, index, member), f"{where} ({member})", over(look, channel_strip(member)))
                for member in people:
                    add((slot, index, member), f"{where} ({member})", channel_strip(member))
    problems += _range_problems(own_strips, strips, config)
    people = {key: value for key, value in pools.get(PEOPLE, {}).items() if key not in POOL_ONLY}
    check("pool.people", {"type": "voip"} | people | {"person": "someone"})
    devices = {key: value for key, value in pools.get(DEVICES, {}).items() if key not in POOL_ONLY}
    check("pool.devices", {"type": "output"} | devices)
    if config.mqtt is None:
        problems += _mqtt_problems(own_strips, scene)
    entities = entity_places(own_strips, scene)
    if config.homeassistant is None:
        problems += _homeassistant_problems(entities)
    if problems:
        raise ConfigError("\n".join(dict.fromkeys(problems)))
    # the people are members of auto in every configuration: the section has defaults for everything
    result = config.model_copy(update={"voip": config.voip or VoipConfig()})
    channel_strips = {name: strip for name, strip in own_strips.items() if strip is not None}
    result._slots = SlotsSetup(scene, data, strips, people, channel_strips, entities)
    return result


def _pool_place(pool: str, scene: Scene, look: Mapping[str, Any], own: Mapping[str, Any]) -> dict[str, Any]:
    """The options of the strip of a place of `pool`, with the look of the pool and the options of the place."""
    if pool in (APPS, AUTO):
        return over({"type": "auto"}, look, own)
    if pool == DEVICES:
        # the devices on its slots: an output strip until a device comes (see `SlotsSetup.device()`)
        return over({"type": "output"}, look, own)
    if pool in scene.apps_pools:
        # a pool of applications of your own: they act as `apps` channels do; `pick` only if asked for
        return over({"type": "auto", "encoder": "media"}, look, own)
    if pool == PEOPLE or pool in scene.people_pools:
        # the people on its slots: the look of [pool.people] and of the place (their names are theirs)
        return over({"type": "voip"}, look, own, {"person": "someone"})
    return {"type": "empty"}


def _members(pool: str, scene: Scene) -> tuple[list[str], list[str]]:
    """
    The channels a pool hands out (`auto` the apps channels without a slot, the others their own), and the person
    channels it has among the people, which look as themselves.
    """
    members = (
        [name for name, channel in scene.channels.items() if channel.type == "apps"]
        if pool in (APPS, AUTO)
        else scene.channels_of(pool)
    )
    people = (
        [name for name, channel in scene.channels.items() if channel.type == "person"]
        if pool in (PEOPLE, AUTO, *scene.people_pools)
        else []
    )
    return list(members), people


def _channel_problems(channels: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """The options of `[channel.*]` that no channel takes: an id, a launch of a person."""
    problems = []
    for name, channel in channels.items():
        if "id" in channel:
            problems.append(f"channel.{name}: id: a channel's id is its name, {name} ([channel.{name}])")
        if channel.get("type") == "person" and ("launch" in channel or "launch_when_running" in channel):
            problems.append(
                f"channel.{name}: launch: the strips of people have none; a launch is a control of a slot ([controls])"
            )
    return problems


def _range_problems(
    own_strips: Mapping[str, StripConfig | None],
    strips: Mapping[tuple[int, int, str | None], StripConfig],
    config: Config,
) -> list[str]:
    """
    The volume ranges with a bottom not below their top: of each channel, and of the places of apps and auto (the only
    ones with a range of their own).
    """
    ranged = [(f"channel.{name}", strip) for name, strip in own_strips.items()]
    ranged += [(f"slots.{slot}[{index}]", strip) for (slot, index, member), strip in strips.items() if member is None]
    problems = []
    for where, strip in ranged:
        if isinstance(strip, BaseStripConfig):
            for part, bottom, top in strip.volume_ranges(config.behavior):
                if bottom >= top:
                    place = f"{where}.{part}" if part else where
                    problems.append(f"{place}: min_volume ({bottom}) is not below max_volume ({top})")
    return problems


def _homeassistant_problems(entities: Mapping[str, object]) -> list[str]:
    """The entities and services of Home Assistant, for a configuration without `[homeassistant]`."""
    return [
        f"{where}.{'service' if isinstance(part, ServiceAction) else 'entity'}: an entity of Home Assistant "
        "needs a [homeassistant] section"
        for where, part in entities.items()
    ]


def _mqtt_problems(own_strips: Mapping[str, StripConfig | None], scene: Scene) -> list[str]:
    """The channels and controls that use Home Assistant, for a configuration without `[mqtt]`."""
    problems = []
    for name, strip in own_strips.items():
        if isinstance(strip, HomeAssistantStripConfig) or (
            isinstance(strip, BaseStripConfig | CustomStripConfig) and strip.uses_home_assistant
        ):
            problems.append(f"channel.{name}: Home Assistant needs an [mqtt] section")
    for slot, entries in scene.controls.items():
        for index, entry in enumerate(entries):
            if entry.uses_home_assistant:
                where = f"controls.{slot}" + (f"[{index}]" if len(entries) > 1 else "")
                problems.append(f"{where}: Home Assistant needs an [mqtt] section")
    return problems


def entity_places(channels: Mapping[str, StripConfig | None], scene: Scene) -> dict[str, EntityBinding | ServiceAction]:
    """
    The parts and actions with entities of Home Assistant by where they are: of the channels, and of `[controls]` (the
    places of pools take words only).
    """
    found: dict[str, EntityBinding | ServiceAction] = {}
    for name, strip in channels.items():
        if isinstance(strip, BaseStripConfig | CustomStripConfig):
            found |= {f"channel.{name}.{where}": part for where, part in strip.entities().items()}
    for slot, entries in scene.controls.items():
        for index, entry in enumerate(entries):
            place = f"controls.{slot}" + (f"[{index}]" if len(entries) > 1 else "")
            found |= {f"{place}.{where}": part for where, part in entry.entities.items()}
    return found
