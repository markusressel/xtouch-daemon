"""
What holds each channel, member of a pool and slot, and which timer runs that will bring or drop it: the explanation
of the last step of a `Simulation`, for the live view (`HoldView`) and `xtouch-daemon why`.
"""

from collections.abc import Callable
from dataclasses import replace

from xtouch_daemon.live.messages import HoldReason, HoldView, Pending
from xtouch_daemon.slots.inputs import (
    App,
    Channel,
    Device,
    Person,
    channel_of,
    device_owner,
    owner_of,
    person_channel_of,
)
from xtouch_daemon.slots.resolver import Shown, resolve
from xtouch_daemon.slots.simulation import Simulation


def member_key(member: App | Channel | Person | Device | None) -> str | None:
    """How the live view names a member: `app:<name>`, `person:<name>`, `device:<node name>`, or the channel."""
    match member:
        case App(name=name):
            return f"app:{name}"
        case Person(channel=None, name=name):
            return f"person:{name}"
        case Device(name=name):
            return f"device:{name}"
        case Person(channel=str(channel)) | Channel(id=channel):
            return channel
        case _:
            return None


class Holds:
    """
    The explanation of the last step of a simulation. `moment` turns the times of its clock into the ones the views
    tell (Unix times, unrounded).
    """

    def __init__(self, simulation: Simulation, moment: Callable[[float], float]):
        self.simulation = simulation
        self.scene = simulation.scene
        self.moment = moment

    def _pending(self, towards: bool, since: float, until: float) -> Pending:
        return Pending(towards, self.moment(since), self.moment(until))

    def _ending(self, ending: tuple[float, float] | None) -> Pending | None:
        return None if ending is None else self._pending(False, *ending)

    def states(self) -> dict[str, Pending]:
        """The `delay_on` or `delay_off` that runs, per state (and mode) that has one."""
        engine = self.simulation.engine
        found = ((name, engine.pending(name)) for name in self.scene.states)
        return {name: self._pending(*pending) for name, pending in found if pending is not None}

    def channel(self, name: str) -> HoldView:
        sim = self.simulation
        reasons = tuple(HoldReason(kind, what) for kind, what in sim.presence.reasons(name, sim.observation))
        pending = sim.presence.pending(name)
        return HoldView(name, name in sim.present, reasons, self._pending(*pending) if pending else None)

    def members(self) -> dict[str, HoldView]:
        """The members of the pools by `member_key`: applications without a channel, people without one, devices."""
        sim, scene = self.simulation, self.scene
        raw, pools, held = sim.observation, sim.pools, sim.members
        views: dict[str, HoldView] = {}

        def add(key: str, playing: bool, what: str, kind: str, ending: tuple[float, float] | None) -> None:
            reasons = (HoldReason(kind if playing else "hold", what),)
            views[key] = HoldView(key, True, reasons, None if playing else self._ending(ending))

        apps = [*pools.playing, *(app for apps in pools.pool_playing.values() for app in apps)]
        for app in dict.fromkeys(apps):
            if owner_of(scene, app) is None:
                add(f"app:{app}", app in raw.playing, app, "playing", held.app_ending(app))
        for attendee in pools.people:
            if person_channel_of(scene, attendee.name) is None:
                there = any(person.name == attendee.name for person in raw.people)
                add(f"person:{attendee.name}", there, attendee.name, "person", held.person_ending(attendee))
        for device in pools.sound_devices:
            if device_owner(scene, device, raw.defaults) is not None:
                continue
            there = any(other.name == device.name for other in raw.sound_devices)
            add(f"device:{device.name}", there, device.description or device.name, "device", held.device_ending(device))
        return views

    def all(self) -> tuple[HoldView, ...]:
        """Each channel in the order of the file, then each member."""
        if self.simulation.inputs is None:
            return ()
        return (*(self.channel(name) for name in self.scene.channels), *self.members().values())

    def slot(self, slot: int, channels: dict[str, HoldView], members: dict[str, HoldView]) -> HoldView | None:
        """
        What holds what a slot shows: the reasons of its channel or member, the states its candidate asks for, and
        the timer that changes it soonest. None for a slot that shows nothing.
        """
        sim = self.simulation
        shown = sim.result.slots[slot] if sim.result is not None else None
        if shown is None or sim.states is None or shown.candidate is None:
            return None
        key = member_key(shown.member) or shown.channel
        if key is None:
            return None
        base = members.get(key) or channels.get(key) or HoldView(key, True)
        candidate = self.scene.stacks[slot][shown.candidate]
        names = sorted(candidate.when.states) if candidate.when is not None else []
        states = self.states()
        reasons = (*base.reasons, *(HoldReason("state", name) for name in names if sim.states.values.get(name)))
        timers = [base.pending, *(states.get(name) for name in names)]
        pending = min((timer for timer in timers if timer is not None), key=lambda timer: timer.until, default=None)
        return replace(base, reasons=reasons, pending=pending)

    def then(self, slot: int) -> Shown | None:
        """What a slot would show once what it shows is gone; None if that is the same (or it shows nothing)."""
        sim = self.simulation
        shown = sim.result.slots[slot] if sim.result is not None else None
        if shown is None or sim.inputs is None or shown.candidate is None:
            return None
        inputs, member = sim.inputs, shown.member
        observation = inputs.observation
        present, pins = inputs.present, dict(inputs.pins)
        channel = shown.channel
        if channel is not None:
            present = present - {channel}
        match member:
            case App(name=name):
                observation = replace(
                    observation,
                    playing=tuple(app for app in observation.playing if app != name),
                    pool_playing={
                        pool: tuple(a for a in apps if a != name) for pool, apps in observation.pool_playing.items()
                    },
                )
            case Person(channel=None, id=person):
                observation = replace(observation, people=tuple(p for p in observation.people if p.id != person))
            case Device(name=name):
                observation = replace(
                    observation, sound_devices=tuple(d for d in observation.sound_devices if d.name != name)
                )
            case _:
                pass
        pins = {
            pinned: kept
            for pinned, kept in pins.items()
            if kept != member and (channel is None or channel_of(kept) != channel)
        }
        after = replace(inputs, present=present, observation=observation, fixed=frozenset(), pins=pins)
        then = resolve(self.scene, after, sim.result).slots[slot]
        return None if (then.pool, then.channel, then.member) == (shown.pool, shown.channel, shown.member) else then
