"""Strips for the playback streams of applications: a configured group of them, or one `auto` picked."""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.loudness import LoudnessFilters, sink_name
from xtouch_daemon.audio.meter import CaptureTarget
from xtouch_daemon.audio.model import AudioState, Stream
from xtouch_daemon.config.buttons import Action
from xtouch_daemon.config.loudness import Profile
from xtouch_daemon.config.values import EncoderMode
from xtouch_daemon.hardware.protocol import Button, Led
from xtouch_daemon.hardware.strip import Strip
from xtouch_daemon.strips.base import Identity, Level, Look, StripEnv, VolumeStrip
from xtouch_daemon.strips.knobs import Knob, MediaKnob, PickKnob
from xtouch_daemon.system.launch import LaunchButton
from xtouch_daemon.system.processes import process_matching

if TYPE_CHECKING:
    from xtouch_daemon.strips.homeassistant import HomeAssistantControls

_LOGGER = logging.getLogger(__name__)

MOVE_RETRY = 1.0
"""Seconds until a stream that didn't go to the loudness filter tries again (its sink may not be ready yet)."""
MOVE_TRIES = 10
"""How often a stream tries to go to the loudness filter before it stays out of it."""


class AppStrip(VolumeStrip):
    """
    The volume of a set of streams. The fader and the encoder set all of them to the same volume, a stream that
    starts later gets it too. The mute button mutes all (or unmutes them when all are muted). The strip shows the
    loudest of them, and the meter the level of all of them together.

    While none of them is there, the strip shows "idle" on a dark LCD, its fader is down and does nothing. The strip
    keeps its volume: the next stream gets it. A paused media player of the applications keeps the strip active (see
    `MediaKnob`): the fader sets the volume the next stream gets. So do a strip with `lit_when_idle` and an
    application that a slot still holds (`holds_volume`, e.g. after a notification sound): the fader and Mute set
    what the next stream gets.

    It changes the volume of the streams themselves, like the per-application sliders of pavucontrol. With `loudness`
    (the id of its channel) and a filter running for it (`audio.loudness`), the streams play through the filter
    instead, at 100 %: the strip moves them there, and the fader, Mute and the balance act on the stream
    that comes out of the filter. The meter shows the streams before the filter (`pre_fader`), or that stream
    (`post_fader`).
    """

    def __init__(
        self,
        strip: Strip,
        env: StripEnv,
        identity: Identity,
        look: Look,
        min_volume: int | None = None,
        max_volume: int | None = None,
        encoder: EncoderMode = "volume",
        controls: HomeAssistantControls | None = None,
    ):
        super().__init__(strip, env, identity, look, min_volume, max_volume, encoder, controls)
        self.streams: dict[int, Stream] = {}
        self.group_volume: int | None = None
        """The volume of the strip: set on the strip, or the loudest stream; None before the first stream."""
        self._muted = False
        """Whether the strip is muted: all its streams were, the last time it had any (as `group_volume`)."""
        self._unmute_next = False
        """Unmuted while it had no stream: the next stream starts unmuted, though the sound server restores it muted."""
        self._unmute_in: set[int] = set()
        """The streams the strip muted before a new loudness filter took the Mute: unmuted when they move in."""
        self._starting: dict[int, tuple[int, int]] = {}
        """
        The new streams the strip set to its volume, while the sound server still reports the volume they started
        with: that one, and the strip's.
        """
        self.launch: LaunchButton | None = None
        """What Select starts while the applications do not run (`launch`)."""
        self.state: AudioState | None = None
        """The state shown last."""
        self.loudness: str | None = None
        """The channel whose loudness filter the streams play through (`loudness`); None for none."""
        self._output: Stream | None = None
        """The stream that comes out of the loudness filter, while there is one."""
        self._moving: set[int] = set()
        self._arriving: set[int] = set()
        """
        The streams moved to the loudness filter, still at their volume: they go to 100 % once a state shows them in it
        (see `_move_in`).
        """
        self._move_failures: dict[int, int] = {}
        """How often each stream failed to go to the loudness filter."""
        self._profile_notice: str | None = None
        """The profile the LCD names after a press of `loudness_profile`, or of `loudness` that turns it on."""
        """The streams on their way to the loudness filter."""

    def player_processes(self) -> tuple[str, ...]:
        """The parts of the names of the processes whose paused media player keeps the strip active; none here."""
        return ()

    def taken_apps(self) -> tuple[str, ...]:
        """What the `apps` channels before this strip's take; none here."""
        return ()

    def streams_in(self, state: AudioState) -> tuple[Stream, ...]:
        raise NotImplementedError

    def runs(self, state: AudioState) -> bool:
        """Whether one of the applications runs, for `launch`: by default when the program of `launch` runs."""
        return self.launch is not None and self.launch.program_runs(self.env.processes())

    @property
    def launches(self) -> bool:
        return self.launch is not None or super().launches

    def update(self, state: AudioState) -> None:
        self.state = state
        super().update(state)

    def action_led(self, button: Button, action: Action, state: AudioState) -> Led:
        if action == "launch" and self.launch is not None:
            return self.launch.led(self.runs(state))
        return super().action_led(button, action, state)

    def action_lit(self, action: str, state: AudioState) -> bool:
        filters = self.env.commands.loudness
        if action == "loudness":
            return self.loudness is not None and filters is not None and filters.is_on(self.loudness)
        if action == "loudness_profile":
            # three profiles: a lit LED could not say which; it lights while the LCD names the new one
            return self.notice is not None and self.notice == self._profile_notice
        return super().action_lit(action, state)

    def do(self, action: str) -> None:
        if action == "launch" and self.launch is not None and self.state is not None:
            self.launch.press(self.runs(self.state))
            return
        if action == "loudness" and self.loudness is not None and (filters := self.env.commands.loudness) is not None:
            filters.toggle(self.loudness)
            if filters.is_on(self.loudness):
                # on again: the LCD names the profile it plays with, as after `loudness_profile`
                self._name_profile(filters.profile(self.loudness))
            return
        if (
            action == "loudness_profile"
            and self.loudness is not None
            and (filters := self.env.commands.loudness) is not None
        ):
            self._name_profile(filters.next_profile(self.loudness))
            return
        super().do(action)

    @property
    def filters(self) -> LoudnessFilters | None:
        """The loudness filters, if the channel has even loudness (`loudness`)."""
        return self.env.commands.loudness if self.loudness is not None else None

    def set_loudness_profile(self, profile: Profile) -> None:
        """Gives its even loudness the profile, and the LCD names it, as after `loudness_profile`."""
        filters = self.filters
        assert filters is not None, "the channel has even loudness"
        assert self.loudness is not None, "even loudness has a channel"
        filters.set_profile(self.loudness, profile)
        self._name_profile(profile)

    def _name_profile(self, profile: str) -> None:
        self._profile_notice = profile
        self.notify(profile)
        self.show()

    def inactive_text(self) -> str:
        return "idle"

    def make_knob(self, encoder: EncoderMode) -> Knob:
        return MediaKnob(self) if encoder == "media" else super().make_knob(encoder)

    def playing(self, state: AudioState) -> bool:
        return any(stream.playing for stream in self.streams_in(state))

    @property
    def holds_volume(self) -> bool:
        """
        Whether the strip stays active without streams, so its volume can be set for the next one: with
        `lit_when_idle`, as long as a slot shows it.
        """
        return self.look.lit_when_idle

    def filter_output(self, state: AudioState) -> Stream | None:
        """The stream that comes out of the loudness filter of the strip, None without one."""
        filters = self.env.commands.loudness
        if self.loudness is None or filters is None or not filters.runs(self.loudness):
            return None
        return state.filter_of(self.loudness)

    def filter_bound(self, state: AudioState) -> frozenset[int]:
        """
        The streams that go to the loudness filter of the strip with `state`: its streams while its filter plays, but
        not those that gave up after `MOVE_TRIES`. A repair of the sound server leaves them to the strip.
        """
        if self.filter_output(state) is None:
            return frozenset()
        return frozenset(
            stream.index for stream in self.streams_in(state) if self._move_failures.get(stream.index, 0) < MOVE_TRIES
        )

    def _ready_streams(self, state: AudioState) -> dict[int, Stream]:
        """
        Its streams whose volume is known (`Stream.ready`), by index. One that just started reads 0 % for a moment: the
        strip would take that 0 as its volume, and give it to the streams that follow (a game opens several at its
        start).
        """
        return {stream.index: stream for stream in self.streams_in(state) if stream.ready}

    def current(self, state: AudioState) -> tuple[Level | None, bool]:
        output = self.filter_output(state)
        if output is not None:
            return self._through(output, state)
        self._output = None
        self._arriving.clear()
        streams = self._ready_streams(state)
        group_volume = self.group_volume
        for index, stream in streams.items():
            if index not in self.streams and group_volume is not None and stream.volume != group_volume:
                _LOGGER.info(f"{self.label}: {stream.app} starts at {group_volume}%")
                self.run_command(self.env.backend.set_stream_volume(index, group_volume), f"volume of {stream.app}")
                self._starting[index] = (stream.volume, group_volume)
            if index not in self.streams and self._muted and not stream.muted:
                # the strip is muted: so is what joins it (e.g. a game started again)
                _LOGGER.info(f"{self.label}: {stream.app} starts muted")
                self.run_command(self.env.backend.set_stream_mute(index, True), f"mute of {stream.app}")
            if index not in self.streams and self._unmute_next and stream.muted:
                _LOGGER.info(f"{self.label}: {stream.app} starts unmuted")
                self.run_command(self.env.backend.set_stream_mute(index, False), f"mute of {stream.app}")
        # a stream whose volume changed has the strip's now (or one set elsewhere since)
        self._starting = {
            index: (started, given)
            for index, (started, given) in self._starting.items()
            if index in streams and streams[index].volume == started
        }
        previous, self.streams = self.streams, streams
        if not streams:
            if group_volume is None:
                return None, self.knob.keeps_active()
            if previous and self.level is not None:
                # as the streams were the last time the strip showed them
                self._muted = self.level.muted
            return Level(group_volume, self._muted), self.knob.keeps_active() or self.holds_volume
        self._unmute_next = False
        # a stream the strip just set counts with that volume until the sound server reports it: what it reports
        # meanwhile is the volume it started with (e.g. 0 % of a game), not one set elsewhere
        known = [
            self._starting[index][1] if index in self._starting else stream.volume
            for index, stream in streams.items()
            if index in previous
        ]
        if known:
            # the streams that were there before show what the volume is (it may have been changed elsewhere)
            volume = max(known)
        elif group_volume is not None:
            # only new streams: they are about to get the volume of the strip
            volume = group_volume
        else:
            volume = max(stream.volume for stream in streams.values())
        self.group_volume = volume
        known_muted = [stream.muted for index, stream in streams.items() if index in previous]
        if known_muted:
            self._muted = all(known_muted)
        # the balance of the first one: they get the same
        balance = streams[min(streams)].balance
        return Level(volume, all(stream.muted for stream in streams.values()), balance), True

    def _through(self, output: Stream, state: AudioState) -> tuple[Level | None, bool]:
        """`current()` with the loudness filter: the streams go to it, the strip shows the stream out of it."""
        assert self.loudness is not None
        sink = sink_name(self.loudness)
        streams = self._ready_streams(state)
        volume, muted = output.volume, output.muted
        if self._output is None or self._output.index != output.index:
            # a new filter (the daemon started it, or again): it plays at the volume of the strip
            if self.group_volume is None and streams and self._output is None and output.volume == 100:
                # its first time: as loud as the streams were
                self.group_volume = max(stream.volume for stream in streams.values())
            if self.group_volume is not None and output.volume != self.group_volume:
                volume = self.group_volume
                self.run_command(self.env.backend.set_stream_volume(output.index, volume), "volume of the filter")
            if self._muted and not output.muted:
                muted = True
                self.run_command(self.env.backend.set_stream_mute(output.index, True), "mute of the filter")
                # the streams the strip itself muted: the filter is muted now, so they play into it unmuted
                self._unmute_in = {index for index, stream in streams.items() if stream.muted}
        self._output = output
        self._moving &= {index for index, stream in streams.items() if stream.sink != sink}
        self._arriving &= set(streams)
        for index in [index for index in self._arriving if streams[index].sink == sink]:
            self._arriving.discard(index)
            self.run_command(self._arrived(streams[index]), f"loudness filter for {streams[index].app}")
        for index, stream in streams.items():
            if stream.sink != sink and index not in self._moving and self._move_failures.get(index, 0) < MOVE_TRIES:
                self._moving.add(index)
                _LOGGER.info(f"{self.label}: {stream.app} plays through the loudness filter")
                self.run_command(self._move_in(stream, sink), f"loudness filter for {stream.app}")
        self.streams = streams
        # as without the filter: all streams muted (e.g. in a mixer) mute the strip too
        muted = muted or (bool(streams) and all(stream.muted for stream in streams.values()))
        self.group_volume, self._muted = volume, muted
        level = Level(volume, muted, output.balance)
        if not streams:
            return level, self.knob.keeps_active() or self.holds_volume
        return level, True

    async def _move_in(self, stream: Stream, sink: str) -> None:
        """
        A stream goes to the loudness filter at 100 %: the strip sets the volume after the filter. It moves first, at
        its volume, and goes to 100 % only once a state shows it in the filter (`_arrived()`): the sound server
        confirms a move before it links the stream to the filter (about 40 ms later, measured), and at 100 % on the
        output meanwhile it would play louder for a moment. In the filter at its volume it plays quieter for that
        moment instead.
        Once it moved, the next state that shows it elsewhere moves it again: something else moved it away meanwhile,
        e.g. the daemon's repair of a boost (`audio.reconcile`) with a state from before this move.
        """
        try:
            await self.env.backend.move_stream(stream.index, sink)
        except AudioCommandError:
            # it stays moving until it tries again, after MOVE_RETRY (`_move_failed()`)
            await self._move_failed(stream)
            raise
        self._moving.discard(stream.index)
        self._move_failures.pop(stream.index, None)
        self._arriving.add(stream.index)

    async def _arrived(self, stream: Stream) -> None:
        """
        A stream is in the loudness filter: it goes to 100 %. It keeps its Mute (the user may have muted this
        application), unless the strip muted it before the filter took over: the filter's output is muted then.
        """
        backend = self.env.backend
        if stream.volume != 100:
            await backend.set_stream_volume(stream.index, 100)
        if stream.index in self._unmute_in:
            self._unmute_in.discard(stream.index)
            if stream.muted:
                await backend.set_stream_mute(stream.index, False)

    async def _move_failed(self, stream: Stream) -> None:
        """
        Until it goes to the filter, the stream plays at the volume of the strip, not at the 100 % it had in the
        filter (after a restart of the sound server it is back on the output): it tries again in a moment.
        """
        self._move_failures[stream.index] = self._move_failures.get(stream.index, 0) + 1
        if self.group_volume is not None and stream.volume != self.group_volume:
            with contextlib.suppress(AudioCommandError):
                await self.env.backend.set_stream_volume(stream.index, self.group_volume)

        async def again() -> None:
            await asyncio.sleep(MOVE_RETRY)
            self._moving.discard(stream.index)
            if self.state is not None:
                self.update(self.state)

        self._tasks.spawn(again(), f"{self.identity.name}: loudness filter for {stream.app} again")

    @property
    def title(self) -> str:
        return self.label

    def carry(self, before: AppStrip) -> None:
        """The volume and mute of the strip of the same channel before a reload (see `SlotMixer.carry`)."""
        if self.group_volume is None:
            self.group_volume, self._muted = before.group_volume, before._muted

    def release(self) -> None:
        """
        What the knob held is gone (see `Knob.keeps_active()`): without streams the strip goes idle, unless something
        else holds it (`holds_volume`, e.g. its channel is still present).
        """
        if not self.streams and not self.holds_volume:
            self.active = False
            self.show()

    def meter_targets(self, state: AudioState) -> set[CaptureTarget]:
        if not self.meter:
            return set()
        if (output := self.filter_output(state)) is not None and self.look.meter_point == "post_fader":
            # after the filter and the fader: what comes out of the filter
            return {CaptureTarget(str(output.index), monitor=False)}
        # before the fader: the streams as the applications play them (through the filter at 100 %)
        return {CaptureTarget(str(stream.index), monitor=False) for stream in self.streams_in(state)}

    def is_playing(self, target: CaptureTarget, state: AudioState) -> bool:
        if (output := self.filter_output(state)) is not None and str(output.index) == target.node:
            # the filter plays all the time: what plays through it is what counts
            return any(stream.playing for stream in self.streams_in(state))
        return any(str(stream.index) == target.node and stream.playing for stream in state.streams)

    def target_gain(self, target: CaptureTarget, state: AudioState) -> float | None:
        stream = state.stream(int(target.node)) if target.node is not None and target.node.isdigit() else None
        if stream is None:
            return None
        output = self.filter_output(state)
        if output is not None and output.muted and stream.sink == sink_name(output.loudness or ""):
            # a stream in the muted filter: silenced, as the strip is
            return 0.0
        return stream.gain

    async def apply_volume(self, percent: int) -> None:
        self.group_volume = percent
        await self._for_all(lambda index: self.env.backend.set_stream_volume(index, percent), "volume")

    async def apply_mute(self, muted: bool) -> None:
        if self._output is None and not self.streams:
            # for the next stream (`holds_volume`)
            self._muted, self._unmute_next = muted, not muted
        await self._for_all(lambda index: self.env.backend.set_stream_mute(index, muted), "mute")
        # through the filter, the strip is also muted when all its streams are (muted elsewhere): they come back too
        if not muted and self._output is not None and self.streams and all(s.muted for s in self.streams.values()):
            await asyncio.gather(
                *(self.env.backend.set_stream_mute(index, False) for index in self.streams), return_exceptions=True
            )

    async def apply_balance(self, balance: float) -> None:
        await self._for_all(lambda index: self.env.backend.set_stream_balance(index, balance), "balance")

    async def _for_all(self, command: Callable[[int], object], what: str) -> None:
        # through the loudness filter, the strip sets the stream out of it
        targets = [self._output.index] if self._output is not None else list(self.streams)
        results = await asyncio.gather(*(command(index) for index in targets), return_exceptions=True)  # type: ignore[arg-type]
        for result in results:
            if isinstance(result, Exception):
                _LOGGER.warning(f"{self.label}: {what}: {result}")


class AppGroupStrip(AppStrip):
    """
    The streams of the applications whose name or binary contains one of `patterns` (ignoring case). `processes` are
    the parts of the names of their processes (by default `patterns`), which count as the applications running.
    `taken`: what the `apps` channels before this one take; their applications are theirs, not this strip's.
    """

    def __init__(  # noqa: PLR0913  # takes its collaborators
        self,
        strip: Strip,
        env: StripEnv,
        identity: Identity,
        patterns: tuple[str, ...],
        look: Look,
        min_volume: int | None = None,
        max_volume: int | None = None,
        encoder: EncoderMode = "volume",
        controls: HomeAssistantControls | None = None,
        processes: tuple[str, ...] | None = None,
        taken: tuple[str, ...] = (),
    ):
        super().__init__(strip, env, identity, look, min_volume, max_volume, encoder, controls)
        self.patterns = patterns
        self.taken_before = taken
        self.processes = patterns if processes is None else processes

    def player_processes(self) -> tuple[str, ...]:
        return self.processes

    @property
    def holds_volume(self) -> bool:
        """
        With `lit_when_idle`; and while the channel is still present after it played (its `absent_after`,
        `keep_while_visible`): the slot keeps it, so the strip stays and its fader sets what the next stream plays at.
        """
        return self.look.lit_when_idle or (self.group_volume is not None and self.env.present(self.identity.id))

    def taken_apps(self) -> tuple[str, ...]:
        return self.taken_before

    def streams_in(self, state: AudioState) -> tuple[Stream, ...]:
        return state.streams_matching(self.patterns, self.taken_before)

    def runs(self, state: AudioState) -> bool:
        """
        An application of the group has a stream, or a process whose name contains one of `processes` runs (like the
        `processes` of a state), or the program of `launch`: a silent voice chat runs too.
        """
        return (
            bool(self.streams_in(state))
            or process_matching(self.processes, self.env.processes()) is not None
            or super().runs(state)
        )

    def recording(self, state: AudioState) -> bool:
        return state.records_matching(self.patterns, self.taken_before)


class PickSlot(Protocol):
    """Where the `pick` encoder of an `auto` strip picks and pins its application."""

    @property
    def pinned(self) -> bool: ...

    def position(self) -> tuple[int, int] | None:
        """Which of how many candidates the slot has, None for none of them."""
        ...

    def pick(self, steps: int) -> None: ...
    def toggle_pin(self) -> None: ...

    def pool_apps(self) -> tuple[str, ...]:
        """The applications that play of the pool of your own the slot shows, none for a built-in pool."""
        ...


class AutoStrip(AppStrip):
    """
    The streams of the application the slots gave the strip, under its alias. Dark while it has none. With
    `encoder = "pick"`, the encoder picks the application (`slot`, which the binder gives it) and a push pins it.
    """

    def __init__(  # noqa: PLR0913  # takes its collaborators
        self,
        strip: Strip,
        env: StripEnv,
        identity: Identity,
        aliases: dict[str, str],
        look: Look,
        min_volume: int | None = None,
        max_volume: int | None = None,
        encoder: EncoderMode = "volume",
        controls: HomeAssistantControls | None = None,
    ):
        super().__init__(strip, env, identity, look, min_volume, max_volume, encoder, controls)
        self.aliases = aliases
        self.app: str | None = None
        self.slot: PickSlot | None = None
        """Where it picks its application: the slot of channels and states."""

    def make_knob(self, encoder: EncoderMode) -> Knob:
        return PickKnob(self) if encoder == "pick" else super().make_knob(encoder)

    @property
    def holds_volume(self) -> bool:
        """
        While a slot holds its application (it played, or is picked): the fader sets what it plays at next, whatever
        `lit_when_idle` says.
        """
        return self.app is not None

    def current(self, state: AudioState) -> tuple[Level | None, bool]:
        level, active = super().current(state)
        if self.streams and self.app is not None:
            # it plays again: what was set meanwhile is applied
            self.env.held_volumes.pop(self.app, None)
        return level, active

    def _keep_for_next(self) -> None:
        """Set without a stream: the next stream of the application gets it, on whatever strip it plays then."""
        if self.app is not None and not self.streams and self.group_volume is not None:
            self.env.held_volumes[self.app] = (self.group_volume, self._muted)

    async def apply_volume(self, percent: int) -> None:
        await super().apply_volume(percent)
        self._keep_for_next()

    async def apply_mute(self, muted: bool) -> None:
        """Mutes its application; on a slot of a pool of your own, all the applications of the pool that play."""
        await super().apply_mute(muted)
        self._keep_for_next()
        others = [app for app in (self.slot.pool_apps() if self.slot is not None else ()) if app != self.app]
        if not others or self.state is None:
            return
        streams = [stream.index for app in others for stream in self.state.streams_of_app(app)]
        results = await asyncio.gather(
            *(self.env.backend.set_stream_mute(index, muted) for index in streams), return_exceptions=True
        )
        for result in results:
            if isinstance(result, Exception):
                _LOGGER.warning(f"{self.label}: mute: {result}")

    def set_look(self, look: Look) -> None:
        # the label is the application's
        self.look = look
        self._rebind_parts()

    def assign(self, app: str | None) -> None:
        if app == self.app:
            return
        self.app = app
        self.label = "" if app is None else self.aliases.get(app, app)
        # a new application keeps its own volume, and its own player
        self.streams = {}
        self._starting = {}
        self._muted = False
        self._unmute_next = False
        self.group_volume = None
        if app is not None and (held := self.env.held_volumes.get(app)) is not None:
            # set while it played nothing: its next stream gets it
            self.group_volume, self._muted = held
            self._unmute_next = not self._muted
        self.knob.reset()

    def streams_in(self, state: AudioState) -> tuple[Stream, ...]:
        return state.streams_of_app(self.app) if self.app is not None else ()

    def runs(self, state: AudioState) -> bool:
        """The strip has an application (it plays, was picked, or its hold time is not over), or `launch`'s runs."""
        return self.app is not None or super().runs(state)

    def recording(self, state: AudioState) -> bool:
        return self.app is not None and state.records_app(self.app)

    def inactive_text(self) -> str:
        return "" if self.app is None else "idle"

    @property
    def title(self) -> str:
        return self.label or "auto"
