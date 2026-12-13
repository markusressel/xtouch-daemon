"""
The distinct outcomes of a configuration: every combination of the modes, states and presence its stacks ask about
that changes what the slots show, as `check-config`, `simulate --table` and the GUI's grid show them.
"""

import itertools
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from xtouch_daemon.config.presets import Kind, expand, expand_known
from xtouch_daemon.slots.inputs import Attendee, Observation, SoundDevice, devices_of, owner_of, pool_of_app
from xtouch_daemon.slots.model import (
    APPS,
    AUTO,
    BUILT_IN,
    DEFAULT,
    DEVICES,
    PEOPLE,
    AppsPoolConfig,
    PeoplePoolConfig,
    Scene,
)
from xtouch_daemon.slots.resolver import SLOTS, Inputs, Result, resolve
from xtouch_daemon.slots.states import Override, States, composed_order


@dataclass(frozen=True)
class Outcome:
    label: str
    """The combination, e.g. `gaming and call, people present`."""
    slots: tuple[str, ...]
    """What each slot shows: a channel, a pool, or `-`."""
    mode: str = DEFAULT
    on: tuple[str, ...] = ()
    """The states that are on."""
    flipped: tuple[str, ...] = ()
    """The channels and pools of channels that are absent, the built-in pools that are present, see `simulate()`."""


PEOPLE_NAMES = ("Alice", "Bob", "Carol", "Dave", "Eve", "Frank", "Grace", "Heidi")
"""The people of a simulated call, in their order."""


def dimensions(scene: Scene) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """
    The states (modes excluded) and the channels and pools whose presence the stacks ask about, in their order, and
    `apps`, `people` and `devices` where stacks name them (with members, they fill their slots). A composed state is no
    dimension of its own but follows from the states it names, so the table never has `call` together with `not
    call`.
    """
    states: dict[str, None] = {}
    presence: dict[str, None] = {}
    for slot in SLOTS:
        for candidate in scene.stacks[slot]:
            if candidate.when is None:
                continue
            states.update((name, None) for name in _sourced(scene, candidate.when.states) if name in scene.states)
            for target in sorted(candidate.when.presence, key=lambda target: target or ""):
                name = target if target is not None else candidate.show
                assert name is not None, "the model has no present on - (nothing)"
                presence[name] = None
    for pool in (APPS, PEOPLE, DEVICES, *scene.apps_pools, *scene.people_pools):
        if any(candidate.show == pool for slot in SLOTS for candidate in scene.stacks[slot]):
            presence[pool] = None
    return tuple(name for name in states if not scene.states[name].mode), tuple(presence)


def outcomes(scene: Scene) -> list[Outcome]:
    """One row per combination that shows something no simpler combination shows."""
    states, presence = dimensions(scene)
    asked = {
        name
        for slot in SLOTS
        for c in scene.stacks[slot]
        if c.when is not None
        for name in _sourced(scene, c.when.states)
    }
    modes = [DEFAULT, *(mode for mode in scene.modes if mode in asked)]
    combinations = [
        (mode, on, flipped)
        for mode in modes
        for count in range(len(states) + len(presence) + 1)
        for on_count in range(min(count, len(states)) + 1)
        for on in itertools.combinations(states, on_count)
        for flipped in itertools.combinations(presence, count - on_count)
    ]
    # the simplest first: fewer states and presence changes, the default mode before others
    combinations.sort(key=lambda c: (len(c[1]) + len(c[2]) + (c[0] != DEFAULT), len(c[2]), modes.index(c[0])))
    rows: list[Outcome] = []
    seen: set[tuple[str, ...]] = set()
    for mode, on, flipped in combinations:
        slots = _outcome(scene, mode, set(on), set(flipped))
        if slots not in seen:
            seen.add(slots)
            rows.append(Outcome(_label(scene, mode, on, flipped), slots, mode, on, flipped))
    return rows


@dataclass(frozen=True)
class Change:
    """A combination in which two configurations show something else (see `changes()`)."""

    label: str
    mode: str
    on: tuple[str, ...]
    flipped: tuple[str, ...]
    before: tuple[str, ...] | None
    """What each slot showed; None where the combination names a mode or state the old one doesn't have."""
    after: tuple[str, ...] | None
    """What each slot shows now; None where the new configuration doesn't have one of its names any more."""

    @property
    def slots(self) -> tuple[int, ...]:
        """The slots (from 1) that show something else; all of them where one side has no such combination."""
        if self.before is None or self.after is None:
            return tuple(range(1, len(SLOTS) + 1))
        return tuple(n for n, (old, new) in enumerate(zip(self.before, self.after, strict=True), start=1) if old != new)


def changes(before: Scene, after: Scene) -> list[Change]:
    """
    Where `after` shows something else than `before`: each combination of either table (`outcomes()`) in both, in the
    order of the new table, then those only the old one has.
    """
    rows = {(row.mode, row.on, row.flipped): row.label for row in outcomes(after)}
    for row in outcomes(before):
        rows.setdefault((row.mode, row.on, row.flipped), row.label)
    result: list[Change] = []
    for (mode, on, flipped), label in rows.items():
        old, new = _shown(before, mode, on, flipped), _shown(after, mode, on, flipped)
        if old != new:
            result.append(Change(label, mode, on, flipped, old, new))
    return result


def _shown(scene: Scene, mode: str, on: tuple[str, ...], flipped: tuple[str, ...]) -> tuple[str, ...] | None:
    """
    What the slots of `scene` show in a combination; None where it names a mode or state the scene doesn't have. A
    channel or pool it doesn't have is left out: absent is all a channel can be in a file without it.
    """
    if not (mode == DEFAULT or mode in scene.modes) or not all(name in scene.states for name in on):
        return None
    known = {name for name in flipped if name in scene.channels or name in scene.pools}
    return _outcome(scene, mode, set(on), known)


def notes(scene: Scene) -> list[str]:
    """
    What `check-config` points out in a valid configuration: candidates that never show, and people that can sit
    nowhere.
    """
    result: list[str] = []
    for slot in SLOTS:
        stack = scene.stacks[slot]
        for above, candidate in itertools.pairwise(stack):
            if above.when is None and above.show in scene.pools and candidate.show in scene.channels:
                result.append(
                    f"slots.{slot}: {candidate} never shows: {above.show} always holds, and a slot it has no member "
                    "for goes to the pool or - right below it"
                )
                break
    shown = {candidate.show for stack in scene.stacks.values() for candidate in stack}
    result.extend(
        f"pool {name} is on no slot, so it takes no one"
        for name in (*scene.apps_pools, *scene.people_pools)
        if name not in scene.named
    )
    asked = bool(scene.people.model_fields_set or scene.people.model_extra) or any(
        channel.type == "person" and channel.in_pool for channel in scene.channels.values()
    )
    if asked and not shown & {PEOPLE, AUTO}:
        result.append("people: no slot shows people or auto, so the people of the voice chat sit nowhere")
    return result


def table(rows: list[Outcome]) -> str:
    """The rows as text, with neighboring slots that always show the same merged (`3-6`)."""
    groups: list[list[int]] = []
    for index in range(len(SLOTS)):
        if groups and all(row.slots[index] == row.slots[groups[-1][0]] for row in rows):
            groups[-1].append(index)
        else:
            groups.append([index])
    heads = [str(g[0] + 1) if len(g) == 1 else f"{g[0] + 1}-{g[-1] + 1}" for g in groups]
    cells = [[row.label, *(row.slots[g[0]] for g in groups)] for row in rows]
    widths = [max(len(text) for text in column) for column in zip(["when", *heads], *cells, strict=True)]
    lines = [["when", *heads], *cells]
    return "\n".join(
        "  ".join(text.ljust(width) for text, width in zip(line, widths, strict=True)).rstrip() for line in lines
    )


def states_for(scene: Scene, mode: str, on: Iterable[str]) -> dict[str, bool]:
    """
    The value of every state and mode with `mode` and the states `on` on, the others off, and the composed ones
    that aren't in `on` from those (a composed state may name another one after it, so they go in their order).
    """
    on = set(on)
    values = {name: name in on for name in scene.states}
    values.update({name: name == mode for name in scene.modes})
    values[DEFAULT] = mode == DEFAULT
    for name in composed_order(scene):
        if name not in on:
            values[name] = scene.conditions[name].holds(values, lambda target: False)
    return values


def simulate(
    scene: Scene,
    mode: str,
    on: Iterable[str],
    flipped: Iterable[str],
    people: int = 0,
    apps: int = 0,
    devices: int = 0,
) -> Result:
    """
    What the slots show in the mode with the states `on` on: the channels and pools of channels are present, the
    built-in pools empty, except those `flipped` (absent; `auto`: an application plays; `apps` and `people`: as many
    as there are slots). `people`, `apps` and `devices`: so many people in the call, applications that play and
    outputs without a channel.
    """
    flipped = set(flipped)
    values = states_for(scene, mode, on)
    gone = {channel for name in flipped if not _fills(scene, name) for channel in _channels_of(scene, name)}
    present = frozenset(name for name in scene.channels if name not in gone)
    apps = max(apps, len(SLOTS) if APPS in flipped else 1 if AUTO in flipped else 0)
    people = max(people, len(SLOTS) if PEOPLE in flipped else 0)
    devices = max(devices, len(SLOTS) if DEVICES in flipped else 0)
    names = (*PEOPLE_NAMES, *(f"Person {n}" for n in range(len(PEOPLE_NAMES) + 1, people + 1)))[:people]
    own_apps, own_people = _members_of_pools(scene, flipped)
    listed = [name for name in own_people if name not in names]
    observation = Observation(
        playing=(*own_apps, *(f"app {n}" for n in range(1, apps + 1))),
        voice_chat=people > 0 or bool(listed),
        people=tuple(Attendee(name, name) for name in (*listed, *names)),
        sound_devices=tuple(SoundDevice(f"device_{n}", f"Device {n}", "output") for n in range(1, devices + 1)),
    )
    return resolve(scene, Inputs(values, present, _with_pools(scene, observation), order=(*listed, *names)))


@dataclass(frozen=True)
class Situation:
    """
    A what-if the daemon runs on the device (see `docs/development/design/previews.md`): the mode, the states
    that are on, the channels and pools `flipped` (as in `simulate()`), and so many people, applications and devices.
    """

    mode: str = DEFAULT
    on: frozenset[str] = field(default_factory=frozenset[str])
    flipped: frozenset[str] = field(default_factory=frozenset[str])
    people: int = 0
    apps: int = 0
    devices: int = 0

    def choices(self, scene: Scene) -> tuple[dict[str, Override], str]:
        """
        The overrides and the mode picked that make the states and the mode those of the situation; composed states
        follow the states they name.
        """
        composed = set(composed_order(scene))
        overrides = {
            name: Override.ON if name in self.on else Override.OFF
            for name, state in scene.states.items()
            if not state.mode and name not in composed
        }
        return overrides, self.mode

    def absent(self, scene: Scene) -> frozenset[str]:
        """The custom channels the situation makes absent (flipped, or in a pool that is): no `present` tells them."""
        flipped = (channel for name in self.flipped if not _fills(scene, name) for channel in _channels_of(scene, name))
        return frozenset(name for name in flipped if name in scene.channels and scene.channels[name].type == "custom")

    def observation(self, scene: Scene, real: Observation) -> Observation:
        """
        What the sound server and the voice chat would show in the situation: a present channel has something to
        control, an absent one nothing; the pools get stand-ins, real ones first (`real`: what is there now, so their
        strips have audio behind them), then made-up ones.
        """
        flipped = set(self.flipped)
        gone = {channel for name in flipped if not _fills(scene, name) for channel in _channels_of(scene, name)}
        playing: list[str] = []
        players: set[str] = set()
        devices: set[str] = set()
        people: list[Attendee] = []
        for name, channel in scene.channels.items():
            if name in gone:
                continue
            match channel.type:
                case "apps" if channel.streams:
                    playing.append(channel.streams[0])
                    if channel.needs_player:
                        # a stand-in player of its processes
                        players.update(expand_known(channel.match, Kind.PROCESSES)[:1])
                case "output" | "input":
                    devices.update(channel.devices)
                case "person" if channel.people:
                    people.append(Attendee(channel.people[0], channel.people[0]))
        apps = max(self.apps, len(SLOTS) if APPS in flipped else 1 if AUTO in flipped else 0)
        count = max(self.people, len(SLOTS) if PEOPLE in flipped else 0)
        sounds = max(self.devices, len(SLOTS) if DEVICES in flipped else 0)
        real_apps = [app for app in real.playing if owner_of(scene, app) is None]
        made_up_apps = (f"App {n}" for n in itertools.count(1))
        own_apps, own_people = _members_of_pools(scene, flipped)
        playing += own_apps
        people += (Attendee(name, name) for name in own_people)
        playing += itertools.islice(itertools.chain(real_apps, made_up_apps), apps)
        # people of `person` channels are there as the situation says, not as stand-ins
        named = {
            name.lower() for channel in scene.channels.values() if channel.type == "person" for name in channel.people
        }
        named |= {name.lower() for name in own_people}
        real_people = [person for person in real.people if person.name.lower() not in named]
        made_up_people = (
            Attendee(name, name)
            for name in itertools.chain(PEOPLE_NAMES, (f"Person {n}" for n in itertools.count(len(PEOPLE_NAMES) + 1)))
            if name.lower() not in named and name not in {person.name for person in real_people}
        )
        stand_ins = list(itertools.islice(itertools.chain(real_people, made_up_people), count))
        real_devices = [SoundDevice(device.name, str(device), device.direction) for device in devices_of(scene, real)]
        made_up_devices = (SoundDevice(f"device_{n}", f"Device {n}", "output") for n in itertools.count(1))
        sound_devices = list(itertools.islice(itertools.chain(real_devices, made_up_devices), sounds))
        people += stand_ins
        return _with_pools(
            scene,
            Observation(
                playing=tuple(playing),
                voice_chat=bool(people),
                people=tuple(people),
                devices=frozenset(devices),
                sound_devices=tuple(sound_devices),
                defaults=real.defaults,
                absent=self.absent(scene),
                players=frozenset(players),
            ),
        )


def _outcome(scene: Scene, mode: str, on: set[str], flipped: set[str]) -> tuple[str, ...]:
    result = simulate(scene, mode, on, flipped)
    return tuple(shown.pool or shown.channel or "-" for shown in result.slots.values())


def _label(scene: Scene, mode: str, on: tuple[str, ...], flipped: tuple[str, ...]) -> str:
    states = " and ".join(([] if mode == DEFAULT else [mode]) + list(on))
    changes = [f"{name} {_flipped(scene, name)}" for name in flipped]
    return ", ".join(([states] if states else []) + changes) or DEFAULT


def _with_pools(scene: Scene, observation: Observation) -> Observation:
    """The observation with what each pool of applications of your own takes that plays."""
    return replace(
        observation,
        pool_playing={
            name: tuple(app for app in observation.playing if pool_of_app(scene, app) == name)
            for name in scene.apps_pools
        },
    )


def situation_now(scene: Scene, states: States, present: frozenset[str], result: Result) -> Situation:
    """
    Reality as a situation, for Simulate to start from: the mode and the states that are on, the channels (and pools
    of channels) the stacks ask about flipped while absent, `auto` and the pools of your own flipped while they have
    members, and as many people, applications and devices as `people`, `apps` and `devices` have.
    """
    members = Counter(shown.pool for shown in result.slots.values() if shown.pool and shown.member is not None)
    members.update({pool: len(waiting) for pool, waiting in result.waiting.items()})
    _, presence = dimensions(scene)
    flipped: set[str] = set()
    for name in presence:
        if name in (APPS, PEOPLE, DEVICES):
            continue
        if name == AUTO or _fills(scene, name):
            if members[name]:
                flipped.add(name)
        elif not any(channel in present for channel in _channels_of(scene, name)):
            flipped.add(name)
    on = frozenset(name for name, state in scene.states.items() if not state.mode and states.values.get(name))
    # the applications of `auto` play too (its people and devices are members of `people` and `devices`)
    apps = members[APPS] + members[AUTO]
    return Situation(states.mode, on, frozenset(flipped), members[PEOPLE], apps, members[DEVICES])


def _fills(scene: Scene, name: str) -> bool:
    """Whether `name` is a pool of members (built in, or of applications or people of your own)."""
    return name in BUILT_IN or name in scene.apps_pools or name in scene.people_pools


def _members_of_pools(scene: Scene, flipped: Iterable[str]) -> tuple[list[str], list[str]]:
    """The stand-in applications and people of the pools of your own that are `flipped`: one application, all people."""
    apps: list[str] = []
    people: list[str] = []
    for name in flipped:
        pool = scene.pools.get(name)
        if isinstance(pool, AppsPoolConfig):
            apps.append(expand(pool.match, Kind.STREAMS)[0])
        elif isinstance(pool, PeoplePoolConfig):
            people.extend(pool.people)
    return apps, people


def _flipped(scene: Scene, name: str) -> str:
    """What flipping a channel or pool means: absent, `auto` present, the pools of members fill their slots."""
    return "present" if name == AUTO else "fill" if _fills(scene, name) else "absent"


def _channels_of(scene: Scene, name: str) -> tuple[str, ...]:
    """A channel, or the channels of a pool of channels."""
    return scene.channels_of(name) if name in scene.pools else (name,)


def _sourced(scene: Scene, names: Iterable[str]) -> list[str]:
    """The states `names` stand for: composed ones by the states they name, in turn."""
    result: dict[str, None] = {}
    for name in sorted(names):
        if name in scene.conditions:
            result.update((other, None) for other in _sourced(scene, scene.conditions[name].states))
        else:
            result[name] = None
    return list(result)
