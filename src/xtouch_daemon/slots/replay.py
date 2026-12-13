"""
Replaying recorded observations through a `Simulation`: what the states and slots would have done, when, and how
often a slot went back and forth.
"""

import math
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from xtouch_daemon.slots.inputs import Observation
from xtouch_daemon.slots.model import Scene
from xtouch_daemon.slots.resolver import SLOTS
from xtouch_daemon.slots.simulation import Simulation

FLAP_WINDOW = 60.0
"""A slot that goes back to what it showed within this many seconds flaps."""
MAX_STEPS_BETWEEN = 1000
"""At most this many deadlines between two observations (delays and dwell times ending)."""


@dataclass(frozen=True)
class Event:
    at: float
    text: str


@dataclass
class Report:
    events: list[Event] = field(default_factory=list)
    changes: dict[int, int] = field(default_factory=lambda: dict.fromkeys(SLOTS, 0))
    """Per slot, how often it changed."""
    flaps: list[Event] = field(default_factory=list)
    """Slots that went back to what they showed shortly before."""
    on_time: dict[str, float] = field(default_factory=dict)
    """Per state and mode, the seconds it was on."""
    start: float = 0.0
    end: float = 0.0

    def summary(self) -> list[str]:
        hours = (self.end - self.start) / 3600
        lines = [f"{hours:.1f} h replayed, {sum(self.changes.values())} slot changes, {len(self.flaps)} flaps"]
        lines.append("changes per slot: " + ", ".join(f"{slot}: {count}" for slot, count in self.changes.items()))
        lines += [f"{name} on for {_duration(seconds)}" for name, seconds in self.on_time.items() if seconds]
        return lines


def _duration(seconds: float) -> str:
    return f"{seconds:.0f} s" if seconds < 120 else f"{seconds / 60:.0f} min"


def clock(at: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(at))


def replay(scene: Scene, log: Iterable[tuple[float, Observation]], simulation: Simulation | None = None) -> Report:
    replayer = _Replayer(simulation or Simulation(scene))
    for at, observation in log:
        replayer.observe(observation, at)
    if replayer.previous is not None:
        # the delays and dwell times still pending at the end of the log
        replayer.until(math.inf)
    return replayer.report


@dataclass
class _Replayer:
    """Steps a simulation through the observations of a log, and reports what changed."""

    simulation: Simulation
    report: Report = field(default_factory=Report)
    history: dict[int, list[tuple[float, str]]] = field(default_factory=lambda: {slot: [] for slot in SLOTS})
    """What each slot showed since when, as text."""
    last_states: dict[str, bool] = field(default_factory=dict)
    previous: tuple[float, Observation] | None = None

    def observe(self, observation: Observation, at: float) -> None:
        """The next observation of the log: the deadlines before it, then it."""
        if self.previous is None:
            self.report.start = at
        else:
            self.until(at)
        self.step(observation, at)
        self.previous = (at, observation)
        self.report.end = at

    def until(self, end: float) -> None:
        """Steps at the deadlines after the previous observation, before `end`."""
        assert self.previous is not None
        for _ in range(MAX_STEPS_BETWEEN):
            deadline = self.simulation.deadline()
            if deadline is None or deadline >= end or deadline <= self.previous[0]:
                break
            self.step(self.previous[1], deadline)
            self.previous = (deadline, self.previous[1])
            self.report.end = deadline

    def step(self, observation: Observation, at: float) -> None:
        result = self.simulation.step(observation, at)
        states = self.simulation.states
        assert states is not None
        self._states(states.values, states.reasons, at)
        for slot, shown in result.slots.items():
            self._slot(slot, str(shown), at)

    def _states(self, values: Mapping[str, bool], reasons: Mapping[str, str], at: float) -> None:
        """The states that went on or off, and how long each was on."""
        report = self.report
        for name, value in values.items():
            if name in self.last_states and self.last_states[name] != value:
                why = f" ({reasons[name]})" if value and reasons[name] else ""
                report.events.append(Event(at, f"{name} {'on' if value else 'off'}{why}"))
        if self.last_states and self.previous is not None:
            for name, value in self.last_states.items():
                if value:
                    report.on_time[name] = report.on_time.get(name, 0.0) + at - self.previous[0]
        self.last_states.clear()
        self.last_states.update(values)

    def _slot(self, slot: int, text: str, at: float) -> None:
        """What a slot shows now (`text`): a change, and a flap if it went back to what it showed before."""
        past = self.history[slot]
        if past and past[-1][1] != text:
            self.report.changes[slot] += 1
            self.report.events.append(Event(at, f"slot {slot}: {past[-1][1]} -> {text}"))
            # back within the window since it changed away from it
            if len(past) >= 2 and past[-2][1] == text and at - past[-1][0] <= FLAP_WINDOW:
                self.report.flaps.append(Event(at, f"slot {slot}: {past[-1][1]} and back to {text}"))
        if not past or past[-1][1] != text:
            past.append((at, text))
