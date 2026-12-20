"""
Running a configuration of channels, states and slots on the device (the prototype of
docs/development/design/slots/index.md): the `SlotEngine` feeds a `Simulation` with what the sound server, the
processes and the voice chat show, and takes the requests (a mode, an override, a pin); its result says what the
`SlotMixer` (`daemon.binder`) puts on each strip of the device.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from xtouch_daemon.audio.media import MediaPlayers, process_names
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.config.model import Config
from xtouch_daemon.config.values import color_of
from xtouch_daemon.daemon.slot_files import (
    CHOICES_FILE_NAME,
    PEOPLE_FILE_NAME,
    Choices,
    read_choices,
    read_people,
    write_choices,
    write_people,
)
from xtouch_daemon.hardware.protocol import Color
from xtouch_daemon.live.messages import KeptApp, SlotsState, SlotView, StateView, VoipState
from xtouch_daemon.slots.holds import Holds, member_key
from xtouch_daemon.slots.inputs import App, Channel, Member, excluded, owner_of, pool_of_app
from xtouch_daemon.slots.model import APPS, AUTO, DEFAULT
from xtouch_daemon.slots.outcomes import Situation, situation_now
from xtouch_daemon.slots.recording import Observer, stream_name
from xtouch_daemon.slots.resolver import Inputs, Result
from xtouch_daemon.slots.simulation import Simulation
from xtouch_daemon.slots.states import Override, States
from xtouch_daemon.system.processes import descends_from

_LOGGER = logging.getLogger(__name__)

BATCH = 0.1
"""Changes are resolved together this long after the first one (a game starts several streams and a process)."""
PROCESS_INTERVAL = 2.0
"""How often the processes are scanned for the states."""


class SlotEngine:
    """
    The slots of a configuration (which has `slots`) over time: `step()` after each look at the system, `deadline()`
    when the next one is due without a change. It outlives the configuration: `reconfigure()` goes on with a new one
    (a reload). Overrides, the mode picked and the people are kept across restarts in `state_dir`.
    """

    def __init__(
        self,
        config: Config,
        state_dir: Path | None = None,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], float] = time.time,
        logger: logging.Logger = _LOGGER,
    ):
        """
        `state_dir` keeps the choices and the people (None: nowhere); `wall_clock` is the clock of the files; `logger`
        is where the states and slots are logged (a twin logs elsewhere).
        """
        self.logger = logger
        self.config = config
        self.scene = config.slots.scene
        self.state_dir = state_dir
        self._clocks = (clock, wall_clock)
        people = state_dir / PEOPLE_FILE_NAME if state_dir is not None else None
        known = read_people(people, clock(), wall_clock()) if people is not None else {}
        overrides, mode = (
            read_choices(state_dir / CHOICES_FILE_NAME, self.scene) if state_dir is not None else ({}, None)
        )
        self.simulation = Simulation(self.scene, overrides, mode, known=known)
        self._kept: tuple[tuple[str, ...], tuple[str, ...]] = ((), ())
        """The people known and those present when the file was written last."""
        self._chosen: Choices = self.choices
        """The choices when the file was written last (or read)."""
        self.pins: dict[int, App | Channel] = {}
        self._focused: dict[str, int] = {}
        """Per application, when it had the focus last (a count of the changes of focus, see `follow_focus()`)."""
        self._focus_count = 0
        """The members pinned to slots of `auto` (the `pick` encoder)."""
        self.picks: dict[int, App] = {}
        """The applications picked for slots of `auto` for the next step; then they keep their slots as members do."""
        self.on_request: Callable[[], None] = lambda: None
        """Called after a request of a slot's encoder, which should show at once."""
        self.observer = Observer()
        self.homeassistant: frozenset[str] = frozenset()
        """The states whose input in Home Assistant is on (`homeassistant = true`, see `daemon.homeassistant`)."""
        self.absent: frozenset[str] = frozenset()
        """The custom channels whose `present` says they are not there (see `daemon.binder`)."""
        self.commands: frozenset[str] = frozenset()
        """The states whose `command` says on (see `daemon.binder`)."""
        self.made_absent: frozenset[str] | None = None
        """
        The custom channels a twin's made-up situation makes absent: when set, they replace `absent` (the situation
        alone says which channels are there, as for every other channel of a twin). None: `absent` counts.
        """
        self.situation: Situation | None = None
        """The what-if the GUI tries on the device (see `simulate()`), None for reality."""
        self.what_if: Simulation | None = None
        """The slots of `situation` over time, next to the real ones (`simulation`), which wait meanwhile."""
        self._thens: tuple[Simulation, Inputs | None, Result | None, dict[int, str | None]] | None = None
        """
        What each slot shows once what it shows is gone (`_then()`), for the step of a simulation it was worked out
        for: it runs the resolver once per slot, and the live view asks for it with every change it sends (a meter, a
        fader that glides), while it changes only with a step.
        """
        self.fixed = False
        """
        Whether the mode picked and the overrides are given from elsewhere only (a virtual twin runs the situation of
        its GUI): the requests that change them (the chord, a control, Home Assistant) are ignored.
        """

    @property
    def active(self) -> Simulation:
        """What the device shows: the situation's slots while one runs, else the real ones."""
        return self.what_if if self.what_if is not None else self.simulation

    def simulate(self, situation: Situation | None) -> None:
        """
        Runs a situation instead of reality from the next step on (None: reality again), in a `Simulation` of its own
        that starts where the real one is: its states are overrides, its mode the one picked, what the sound server
        and the voice chat show is made for it (`Situation.observation`). Nothing of it is kept or told to Home
        Assistant. See `docs/development/design/previews.md`.
        """
        self.situation = situation
        # what the slots show next is of the simulation before: not kept alive until the next view
        self._thens = None
        if situation is None:
            self.what_if = None
            return
        if self.what_if is None:
            self.what_if = Simulation(self.scene)
            self.what_if.carry(self.simulation)
        overrides, mode = situation.choices(self.scene)
        self.what_if.engine.overrides = overrides
        self.what_if.engine.mode_pick = mode

    def reconfigure(self, config: Config) -> None:
        """Goes on with another configuration (a reload): states, channels, members and choices carry over by id."""
        before = self.simulation
        self.config = config
        self.scene = config.slots.scene
        self.simulation = Simulation(self.scene)
        self.simulation.carry(before)
        self._thens = None
        if self.what_if is not None:
            what_if, self.what_if = self.what_if, Simulation(self.scene)
            self.what_if.carry(what_if)
            self.simulate(self.situation)
        self.pins = {slot: member for slot, member in self.pins.items() if slot in self.scene.stacks}
        self._keep_choices()

    @property
    def mode(self) -> str:
        """The mode the device shows (of the situation while one runs)."""
        states = self.active.states
        return states.mode if states is not None else DEFAULT

    @property
    def modes(self) -> tuple[str, ...]:
        """`default` and the modes, in the order of the file."""
        return (DEFAULT, *self.scene.modes)

    @property
    def choices(self) -> Choices:
        engine = self.simulation.engine
        return dict(engine.overrides), engine.mode_pick

    def mode_label(self, mode: str) -> str:
        label = self.scene.states[mode].label if mode in self.scene.states else None
        return label or mode.capitalize()

    def mode_color(self, mode: str) -> Color:
        """The color of the LCDs during the banner of `mode`; white for one without a section (`default`)."""
        return color_of(self.scene.states[mode].color) if mode in self.scene.states else Color.WHITE

    def wall_time(self, moment: float) -> str:
        """A time of the clock of the steps (e.g. when a state got its value) as an ISO time of the wall clock."""
        clock, wall_clock = self._clocks
        return datetime.fromtimestamp(wall_clock() - (clock() - moment), UTC).isoformat(timespec="seconds")

    def unix_time(self, moment: float) -> float:
        """A time of the clock of the steps as a Unix time, to the second."""
        return round(self.exact_time(moment))

    def exact_time(self, moment: float) -> float:
        """A time of the clock of the steps as a Unix time, not rounded (for timers of a few seconds)."""
        clock, wall_clock = self._clocks
        return wall_clock() - (clock() - moment)

    def view(self) -> SlotsState | None:
        """The slots, states and mode for the live view; None before the first step."""
        active = self.active
        result, states = active.result, active.states
        if result is None or states is None:
            return None
        engine = active.engine
        holds = Holds(active, self.exact_time)
        channels = {name: holds.channel(name) for name in self.scene.channels} if active.inputs is not None else {}
        members = holds.members() if active.inputs is not None else {}
        pending = holds.states()
        return SlotsState(
            states.mode,
            engine.mode_pick,
            tuple(
                SlotView(
                    slot,
                    shown.candidate,
                    shown.channel,
                    shown.pool,
                    member_key(shown.member),
                    result.why[slot],
                    holds.slot(slot, channels, members),
                    self._then(holds, slot),
                )
                for slot, shown in result.slots.items()
            ),
            tuple(
                StateView(
                    name,
                    self.value(name),
                    name in self.scene.modes,
                    self.wall_time(states.since[name]) if name in states.since else None,
                    states.reasons.get(name) if self.value(name) else None,
                    engine.overrides.get(name, Override.AUTO).value,
                    tuple((self.unix_time(moment), on) for moment, on in engine.history.get(name, ())),
                    pending.get(name),
                )
                for name in self.scene.states
            ),
            {pool: tuple(member_key(member) or "" for member in members) for pool, members in result.waiting.items()},
            self._now(),
            (*channels.values(), *members.values()),
            self._kept_apps(),
        )

    def _kept_apps(self) -> tuple[KeptApp, ...]:
        """
        The applications without a stream that the real slots still keep: paused players, the `hold` of their pool, a
        present channel. A situation of the preview keeps nothing of the sound server.
        """
        sim, observer = self.simulation, self.observer
        streams = set(sim.observation.playing) - set(observer.held)
        kept = dict.fromkeys([*sim.pools.playing, *(app for apps in sim.pools.pool_playing.values() for app in apps)])
        result: list[KeptApp] = []
        for name in kept:
            if name in streams:
                continue
            paused = name in observer.held
            ending = None if paused else sim.members.app_ending(name)
            until = self.exact_time(ending[1]) if ending is not None else None
            result.append(KeptApp(observer.apps.get(name, name), paused, until))
        return tuple(result)

    def _then(self, holds: Holds, slot: int) -> str | None:
        """
        What the slot shows once what it shows is gone (see `Holds.then`), None for nothing. It depends only on the
        last step of the simulation (its scene, inputs and result, which a step replaces and nothing changes): kept
        until the next step.
        """
        sim = holds.simulation
        thens = self._thens
        if thens is None or thens[0] is not sim or thens[1] is not sim.inputs or thens[2] is not sim.result:
            thens = self._thens = (sim, sim.inputs, sim.result, {})
        known = thens[3]
        if slot not in known:
            after = holds.then(slot)
            known[slot] = None if after is None else member_key(after.member) or after.channel
        return known[slot]

    def _now(self) -> Situation | None:
        """Reality as a situation (see `situation_now`), also while a situation runs; None before the first step."""
        real = self.simulation
        if real.result is None or real.states is None:
            return None
        return situation_now(self.scene, real.states, real.present, real.result)

    def deadline(self) -> float | None:
        """When a delay or a dwell ends, if one is pending: then the slots need another step."""
        return self.active.deadline()

    # -- requests -------------------------------------------------------------------------------------------------

    def pick_mode(self, mode: str | None) -> None:
        """A mode by hand (`default` too), None for the rules; from the next step on."""
        if self.fixed:
            return
        self.simulation.engine.pick_mode(mode)
        self._keep_choices()

    def set_override(self, state: str, value: Override) -> None:
        """The override of a state that is no mode; from the next step on."""
        if self.fixed:
            return
        self.simulation.engine.set_override(state, value)
        self._keep_choices()

    # -- the actions of buttons in [controls] (see `daemon.controls`): they show at once -------------------------

    def value(self, name: str) -> bool:
        """Whether a state is on, or a mode is the mode (in the situation while one runs); False before a step."""
        states = self.active.states
        return states is not None and (states.mode == name if name in self.modes else states.values.get(name, False))

    def cycle_modes(self) -> None:
        """The next mode, as the chord picks it."""
        modes = self.modes
        self.choose_mode(modes[(modes.index(self.mode) + 1) % len(modes)])

    def choose_mode(self, mode: str) -> None:
        """A mode by hand (until the rules want another one)."""
        if self.fixed:
            return
        self.logger.info(f"Mode {mode} (a control)")
        self.pick_mode(mode)
        self.on_request()

    def toggle(self, name: str) -> None:
        """
        A mode: picks it, and the next time gives the choice back to the rules. A state: overrides it to the opposite
        of its value now, and the next time gives it back to its sources.
        """
        if self.fixed:
            return
        engine = self.simulation.engine
        if name in self.scene.modes:
            back = engine.mode_pick == name
            self.logger.info(f"Mode {'auto' if back else name} (a control)")
            self.pick_mode(None if back else name)
        else:
            # the real value: a situation that runs doesn't change what the override does
            states = self.simulation.states
            on = states is not None and states.values.get(name, False)
            value = Override.AUTO if name in engine.overrides else Override.OFF if on else Override.ON
            self.logger.info(f"State {name}: override {value} (a control)")
            self.set_override(name, value)
        self.on_request()

    def pin(self, slot: int, member: App | Channel | None) -> None:
        """Pins a member to a slot of `auto`, None takes the pin away; from the next step on."""
        if member is None:
            self.pins.pop(slot, None)
        else:
            self.pins[slot] = member

    def pick(self, slot: int, app: App) -> None:
        """Puts an application on a slot of `auto` at the next step (one another slot has moves on)."""
        self.picks[slot] = app

    def member(self, slot: int) -> Member | None:
        """What a slot shows of a pool, None before the first step."""
        result = self.active.result
        return result.slots[slot].member if result is not None else None

    def candidates(self, slot: int | None = None) -> list[App]:
        """
        What a slot of `auto` can pick: the applications without a slot of their own, in the order they started. On a
        slot (from 1) that shows a pool of applications of your own: the applications of that pool.
        """
        scene = self.scene
        pool = self.own_pool(slot) if slot is not None else None
        if pool is not None:
            return [
                App(app)
                for app in self.active.pools.pool_playing.get(pool, ())
                if pool_of_app(scene, app) == pool and owner_of(scene, app) is None
            ]
        return [
            App(app) for app in self.active.pools.playing if not excluded(scene, app) and owner_of(scene, app) is None
        ]

    def follow_focus(self, apps: tuple[str, ...]) -> None:
        """
        The window in focus plays as `apps` (names as the slots have them, see `stream_name`). One that plays in a
        pool of applications but has no strip goes onto a slot of that pool: the one whose application had the focus
        longest ago. Pinned slots keep theirs.
        """
        self._focus_count += 1
        for app in apps:
            self._focused[app] = self._focus_count
        result = self.active.result
        if result is None:
            return
        shown = {member for member in (slot.member for slot in result.slots.values()) if isinstance(member, App)}
        for name in apps:
            app = App(name)
            if app in shown:
                continue
            own = pool_of_app(self.scene, name)
            if own is not None:
                pools: tuple[str, ...] = (own,)
            elif app in self.candidates():
                pools = (APPS, AUTO)
            else:
                continue
            slots = [
                slot
                for slot, place in result.slots.items()
                if place.pool in pools and isinstance(place.member, App) and slot not in self.pins
            ]
            if not slots:
                continue
            slot = min(slots, key=lambda slot: self._focused.get(_app_name(result.slots[slot].member), 0))
            self.logger.info(f"Slot {slot}: {name} has the focus")
            self.picks[slot] = app
            self.on_request()
            return

    def next_app(self, slot: int) -> None:
        """The next application on the slot (from 1), while it shows one: `next` of `[controls]`."""
        if isinstance(self.member(slot), App):
            self.slot(slot - 1).pick(1)

    def own_pool(self, slot: int) -> str | None:
        """The pool of applications of your own the slot (from 1) shows, None for another one or none."""
        result = self.active.result
        pool = result.slots[slot].pool if result is not None else None
        return pool if pool in self.scene.apps_pools else None

    def slot(self, index: int) -> EngineSlot:
        """Where the `pick` encoder of the slot (from 0) picks."""
        return EngineSlot(self, index + 1)

    # -- steps ----------------------------------------------------------------------------------------------------

    def step(
        self,
        audio: AudioState,
        processes: frozenset[str],
        voip: VoipState | None,
        held: frozenset[int],
        now: float,
        players: MediaPlayers | None = None,
        visible: frozenset[str] = frozenset(),
    ) -> Result:
        """
        Resolves the slots with what the system shows at `now`; `held` are the slots (from 1) under a finger,
        `players` the media players of the session (a paused one keeps its application, see `Observer`), `visible` the
        processes with a window you can see.
        """
        absent = self.absent if self.made_absent is None else self.made_absent
        observation = self.observer.observe(
            audio,
            processes,
            voip,
            now,
            self.homeassistant,
            absent,
            self.commands,
            players.players if players is not None else (),
            players.paused if players is not None else frozenset(),
            visible,
            frozenset(name for player in players.paused for name in process_names(player))
            if players is not None
            else frozenset(),
            frozenset(name for player in players.paused | players.playing for name in process_names(player))
            if players is not None
            else frozenset(),
        )
        if self.what_if is not None and self.situation is not None:
            # reality waits; nothing of the situation is kept
            what_if = self.what_if
            before, previous = what_if.states, what_if.result
            result = what_if.step(self.situation.observation(self.scene, observation), now, held)
            assert what_if.states is not None
            self._log_states(before, what_if.states)
            self._log_slots(previous, result)
            return result
        before = self.simulation.states
        previous = self.simulation.result
        result = self.simulation.step(observation, now, held, self.picks | self.pins)
        # a pick was asked for once: from now on its application keeps the slot as members do; a held slot (Select
        # pressed with `next`) keeps what it shows, so its pick waits until it is let go
        self.picks = {slot: app for slot, app in self.picks.items() if slot in held}
        states = self.simulation.states
        assert states is not None
        self._log_states(before, states)
        self._keep_people(tuple(person.name for person in observation.people))
        # an override ends at an edge of its state, a mode picked when the rules want another one
        self._keep_choices()
        self._log_slots(previous, result)
        return result

    def _keep_people(self, people: tuple[str, ...]) -> None:
        """Writes the people known when someone came or went (then they were last seen)."""
        known = self.simulation.known
        kept = (tuple(known), people)
        if self.state_dir is None or kept == self._kept:
            return
        self._kept = kept
        clock, wall_clock = self._clocks
        write_people(self.state_dir / PEOPLE_FILE_NAME, known, clock(), wall_clock())

    def _keep_choices(self) -> None:
        """Writes the choices when they changed."""
        choices = self.choices
        if self.state_dir is None or choices == self._chosen:
            return
        self._chosen = choices
        write_choices(self.state_dir / CHOICES_FILE_NAME, choices)

    def _log_states(self, before: States | None, after: States) -> None:
        if before is None:
            on = [name for name, value in after.values.items() if value]
            self.logger.info(f"States at the start: {', '.join(on) or 'none'}")
            return
        for name, value in after.values.items():
            if before.values.get(name) != value:
                why = f" ({after.reasons[name]})" if value and after.reasons.get(name) else ""
                self.logger.info(f"State {name} {'on' if value else 'off'}{why}")

    def _log_slots(self, before: Result | None, after: Result) -> None:
        changes = [
            f"{slot} {shown}"
            for slot, shown in after.slots.items()
            if before is None or str(before.slots[slot]) != str(shown)
        ]
        if not changes:
            return
        self.logger.info(f"Slots: {', '.join(changes)}")
        for slot in after.slots:
            if before is None or str(before.slots[slot]) != str(after.slots[slot]):
                self.logger.debug(f"Slot {slot}: {'; '.join(after.why[slot])}")


class EngineSlot:
    """
    A slot of `auto` or of a pool of applications for the `pick` encoder and Select `next` of its strip: its requests go
    to the engine (see `PickSlot`).
    """

    def __init__(self, engine: SlotEngine, slot: int):
        self.engine = engine
        self.number = slot

    @property
    def pinned(self) -> bool:
        return self.number in self.engine.pins

    def position(self) -> tuple[int, int] | None:
        candidates = self.engine.candidates(self.number)
        member = self.engine.member(self.number)
        return (candidates.index(member), len(candidates)) if isinstance(member, App) and member in candidates else None

    def pick(self, steps: int) -> None:
        candidates = self.engine.candidates(self.number)
        if not candidates:
            return
        member = self.engine.member(self.number)
        if isinstance(member, App) and member in candidates:
            app = candidates[(candidates.index(member) + steps) % len(candidates)]
        else:
            app = candidates[0 if steps > 0 else -1]
        if self.pinned:
            # a pinned slot stays pinned, with the new application
            self.engine.pin(self.number, app)
        self.engine.pick(self.number, app)
        self.engine.on_request()

    def pool_apps(self) -> tuple[str, ...]:
        if self.engine.own_pool(self.number) is None:
            return ()
        return tuple(app.name for app in self.engine.candidates(self.number))

    def toggle_pin(self) -> None:
        """Pins what the slot shows (an application or a channel), or unpins it."""
        member = self.engine.member(self.number)
        if self.pinned:
            self.engine.pin(self.number, None)
        elif isinstance(member, App | Channel):
            self.engine.pin(self.number, member)
        self.engine.on_request()


def _app_name(member: Member | None) -> str:
    return member.name if isinstance(member, App) else ""


def focused_apps(audio: AudioState, pid: int, proc: Path | None = None) -> tuple[str, ...]:
    """
    The applications (as the slots name them) whose streams the process `pid` plays, or one of its children: a
    browser plays from a process of its own.
    """
    found = (
        stream_name(stream.app, stream.binary)
        for stream in audio.streams
        if stream.pid is not None and descends_from(stream.pid, pid, proc)
    )
    return tuple(dict.fromkeys(found))
