"""
What the encoder of a volume strip does (its `encoder` option): a knob turns, is pushed, and lights its ring.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
from typing import TYPE_CHECKING

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.hardware.protocol import RING_MAX, RingMode
from xtouch_daemon.system.tasks import spawn

if TYPE_CHECKING:
    from xtouch_daemon.audio.media import MediaPlayers, Player
    from xtouch_daemon.strips.apps import AppStrip, AutoStrip
    from xtouch_daemon.strips.base import VolumeStrip
    from xtouch_daemon.strips.value import BoundValue

_LOGGER = logging.getLogger(__name__)

SEEK_STEP = 5.0
"""Seconds one step of the encoder seeks in a track."""
PROGRESS_INTERVAL = 0.5
"""How often the ring shows how far the track is, and whether it plays (a paused one blinks at this pace)."""
TRACK_END = 1.0
"""
Seconds before the end of its track at which a paused player counts as finished: its ring is dark as for a stopped
one, not blinking. Players pause at the end of a video instead of stopping (Telegram 41 ms before it).
"""
BALANCE_STEP = 0.05
"""How far one step of the encoder moves the balance (from the center to one side: 20 steps)."""
RING_CENTER = (RING_MAX + 1) // 2


def balance_text(balance: float) -> str:
    """The balance for the LCD: `center`, or the side and how far, e.g. `L 15%` (`L <1%` for a hair off the center)."""
    if balance == 0:
        return "center"
    side, percent = "L" if balance < 0 else "R", round(abs(balance) * 100)
    return f"{side} {percent}%" if percent else f"{side} <1%"


def balance_ring(balance: float) -> tuple[int, bool]:
    """
    The position of the ring for a balance (`RingMode.BOOST_CUT`, from the center), and whether the two LEDs at the
    ends light too: only at the exact center, the default. Each side has 5 positions: the first 4 split the way to the
    side, the last one is the side itself (-1 or 1): a ring that ends there is all the way over, not almost.
    """
    side = RING_CENTER - 1
    # up to a quarter the first step, ..., up to almost all the way the fourth one; only the exact center is none
    steps = side if abs(balance) >= 1 else math.ceil(abs(balance) * (side - 1) - 1e-9) if balance else 0
    return RING_CENTER + (steps if balance > 0 else -steps), balance == 0


def clock(seconds: float) -> str:
    """A position in a track for the LCD: `1:05`, `1:02:05`."""
    minutes, secs = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"


def ring_position(fraction: float) -> int:
    """The position of the ring for 0 (the first LED) .. 1 (the last one)."""
    return round(max(0.0, min(1.0, fraction)) * (RING_MAX - 1)) + 1


class Knob:
    """The encoder of a strip that has something to control (the strip calls these only while it is active)."""

    idle_too = False
    """Whether it works while the strip is idle (dark) too."""

    def __init__(self, owner: VolumeStrip):
        self.owner = owner

    def turn(self, steps: int) -> None:
        raise NotImplementedError

    def push(self, pressed: bool) -> None:
        raise NotImplementedError

    def ring(self) -> tuple[int, RingMode]:
        """What the ring shows: a position (0: off) and a mode."""
        raise NotImplementedError

    def ends(self) -> bool:
        """Whether the two LEDs at the ends of the ring light too (the bit `center` of Mackie Control)."""
        return False

    def describe(self, name: str) -> str | None:
        """What turning and pushing do to `name` (what the strip controls), for the tooltip; None for nothing."""
        return None

    def keeps_active(self) -> bool:
        """Whether the strip stays active without anything to control (see `MediaKnob`)."""
        return False

    def reset(self) -> None:
        """The strip controls something else now (e.g. an `auto` strip another application)."""

    def close(self) -> None:
        """The strip is taken over by another configuration."""


class VolumeKnob(Knob):
    """Fine steps of the volume (`behavior.encoder_step`), a push sets `behavior.reset_volume`."""

    def describe(self, name: str) -> str | None:
        return f"Turn: the volume of {name}. Push: sets {self.owner.env.behavior.reset_volume}%."

    def turn(self, steps: int) -> None:
        self.owner.step_volume(steps)

    def push(self, pressed: bool) -> None:
        if pressed:
            self.owner.reset_volume()

    def ring(self) -> tuple[int, RingMode]:
        return self.owner.volume_ring()


class BalanceKnob(Knob):
    """
    The balance between left and right, shown from the center of the ring; a push centers it. Nothing for mono
    devices and streams. Turns come faster than the sound server carries them out: only the latest is set.
    """

    def __init__(self, owner: VolumeStrip):
        super().__init__(owner)
        self.wanted: float | None = None
        self._setting = False

    @property
    def current(self) -> float | None:
        if self.wanted is not None:
            return self.wanted
        return None if self.owner.level is None else self.owner.level.balance

    def describe(self, name: str) -> str | None:
        return f"Turn: the balance of {name}. Push: centers it."

    def turn(self, steps: int) -> None:
        if (current := self.current) is not None:
            self._set(round(max(-1.0, min(1.0, current + steps * BALANCE_STEP)), 2))

    def push(self, pressed: bool) -> None:
        if pressed and self.current is not None:
            self._set(0.0)

    def ring(self) -> tuple[int, RingMode]:
        if (current := self.current) is None:
            return 0, RingMode.DOT
        return balance_ring(current)[0], RingMode.BOOST_CUT

    def ends(self) -> bool:
        """Centered, the default: the LEDs at the ends light too."""
        return (current := self.current) is not None and balance_ring(current)[1]

    def _set(self, balance: float) -> None:
        self.wanted = balance
        self.owner.strip.set_ring(*self.ring(), self.ends())
        self.owner.notify(balance_text(balance))
        if not self._setting:
            self._setting = True
            self.owner.run_command(self._apply(), "balance")

    async def _apply(self) -> None:
        try:
            while self.wanted is not None:
                balance = self.wanted
                try:
                    await self.owner.apply_balance(balance)
                except AudioCommandError as e:
                    _LOGGER.warning(f"{self.owner.identity.name}: setting the balance: {e}")
                if self.wanted == balance:
                    self.wanted = None
        finally:
            self._setting = False


class PickKnob(Knob):
    """
    Picks the application of an `auto` strip among those without a strip of their own (also while the strip has none
    yet); a push pins it, so it stays after it stopped playing. The ring shows which of them it is, pinned up to there.
    """

    idle_too = True

    def __init__(self, owner: AutoStrip):
        super().__init__(owner)
        self.auto = owner

    def describe(self, name: str) -> str | None:
        return "Turn: picks another application without a strip. Push: pins it, so it stays."

    def turn(self, steps: int) -> None:
        if self.auto.slot is not None:
            self.auto.slot.pick(steps)
            if (position := self.auto.slot.position()) is not None:
                # which of how many: the label names it
                index, count = position
                self.auto.notify(f"{index + 1}/{count}")

    def push(self, pressed: bool) -> None:
        if pressed and self.auto.slot is not None:
            self.auto.slot.toggle_pin()
            # pinned, or the strip picks by itself again
            self.auto.notify("pinned" if self.auto.slot.pinned else "auto")

    def ring(self) -> tuple[int, RingMode]:
        slot = self.auto.slot
        position = slot.position() if slot is not None else None
        if slot is None or position is None:
            return 0, RingMode.DOT
        index, count = position
        fraction = index / (count - 1) if count > 1 else 0.0
        return ring_position(fraction), RingMode.WRAP if slot.pinned else RingMode.DOT


class MediaKnob(Knob):
    """
    The media player of the applications of the strip (MPRIS, see `media.py`): turning seeks by `SEEK_STEP`, a push
    plays or pauses, and the ring fills up with how far the track is: steady while it plays, blinking slowly while it is
    paused, dark while it is stopped or paused at the end of its track (`TRACK_END`). Nothing for applications without
    a player.

    A paused player keeps the strip active after its streams are gone (browsers end them a few seconds after a pause),
    until it is stopped or closed.
    """

    def __init__(self, owner: AppStrip):
        super().__init__(owner)
        self.apps = owner
        self.progress: float | None = None
        self.status: str | None = None
        """`Playing`, `Paused` or `Stopped`; None without a player, or a player that does not tell."""
        self._lit = True
        """Whether a blinking ring is on at the moment."""
        self.finished = False
        """Paused at the end of its track (`TRACK_END`): the ring is dark, the player still keeps the strip."""
        self._last: Player | None = None
        """The player of the streams when the progress was read last."""
        self.held: Player | None = None
        """The paused player that keeps the strip active without streams."""
        self._poller: asyncio.Task[None] | None = None
        self._seek_steps = 0
        """Steps not sought yet: turns come faster than a player seeks."""

    def describe(self, name: str) -> str | None:
        return f"Turn: seeks in the track of {name}. Push: plays or pauses."

    def player(self) -> Player | None:
        players = self.apps.env.players
        if players is None:
            return None
        from xtouch_daemon.audio.media import player_of

        return player_of(players.players, self.apps.streams.values())

    def turn(self, steps: int) -> None:
        players, player = self.apps.env.players, self.player()
        if players is None or player is None:
            return
        seeking = self._seek_steps != 0
        self._seek_steps += steps
        if not seeking:
            self.apps.run_command(self._seek(players, player), "seek")

    async def _seek(self, players: MediaPlayers, player: Player) -> None:
        """Seeks by the steps so far, then shows where the track is; again while more steps came meanwhile."""
        try:
            while steps := self._seek_steps:
                await players.seek(player, steps * SEEK_STEP)
                self._seek_steps -= steps
                position = await players.position(player)
                if position is not None:
                    self.apps.notify(clock(position))
        finally:
            self._seek_steps = 0

    def push(self, pressed: bool) -> None:
        players, player = self.apps.env.players, self.player()
        if pressed and players is not None and player is not None:
            self.apps.run_command(self._play_pause(players, player), "play/pause")

    async def _play_pause(self, players: MediaPlayers, player: Player) -> None:
        # what it becomes: the opposite of what it was (players report their new status late)
        try:
            playing = await players.status(player) == "Playing"
        except AudioCommandError:
            playing = False
        await players.play_pause(player)
        self.apps.notify("paused" if playing else "playing")

    def ring(self) -> tuple[int, RingMode]:
        if self._poller is None and self.apps.env.players is not None:
            self._poller = spawn(self._poll(), f"{self.apps.identity.name}: track")
        if self.progress is None or self.status == "Stopped" or self.finished or not self._lit:
            return 0, RingMode.DOT
        return ring_position(self.progress), RingMode.WRAP

    def keeps_active(self) -> bool:
        if self.held is None and self.status == "Paused":
            # the streams of a paused player are gone
            self.held = self._last
        if self.held is None and not self.apps.streams and (players := self.apps.env.players) is not None:
            # a player paused before this strip saw its streams (the configuration was loaded again, the daemon
            # started): by the processes of the applications
            from xtouch_daemon.audio.media import player_of_processes

            if processes := self.apps.player_processes():
                self.held = player_of_processes(players.paused, processes, taken=self.apps.taken_apps())
        return self.held is not None

    def reset(self) -> None:
        self._last = self.held = None

    def _watched(self, players: MediaPlayers) -> Player | None:
        """The player to show: the one of the streams, else the held one while it is there."""
        if self.apps.streams:
            self.held = None
            self._last = self.player()
            return self._last
        if self.held is not None and self.held not in players.players:
            return None
        return self.held

    async def _poll(self) -> None:
        players = self.apps.env.players
        assert players is not None, "polls only with players"
        while True:
            player = self._watched(players) if self.apps.active else None
            progress = status = None
            finished = False
            if player is not None:
                with contextlib.suppress(AudioCommandError):
                    progress = await players.progress(player)
                    status = await players.status(player)
                    if status == "Paused" and progress:
                        position = await players.position(player)
                        finished = position is not None and position / progress - position <= TRACK_END
            self.progress, self.status, self.finished = progress, status, finished
            if self.held is not None and status in (None, "Stopped"):
                # stopped, closed, or it does not answer any more: nothing keeps the strip active
                self.held = None
                self.apps.release()
            self._lit = not self._lit if status == "Paused" else True
            if self.apps.active:
                self.apps.strip.set_ring(*self.ring())
            await asyncio.sleep(PROGRESS_INTERVAL)

    def close(self) -> None:
        if self._poller is not None:
            self._poller.cancel()


class HomeAssistantKnob(Knob):
    """
    The encoder as `number.<ns>_<id>_encoder` of Home Assistant (e.g. the brightness of a light, by an automation):
    turning sets it, the ring shows it, a push sends `encoder_pressed`/`encoder_released`. Also while the strip is idle.
    """

    idle_too = True

    def __init__(self, owner: VolumeStrip):
        super().__init__(owner)
        # without the entity (Simulate has no MQTT) it is dark, as while Home Assistant is not there
        self.controls = owner.controls
        self.encoder = self.controls.encoder if self.controls is not None else None

    def describe(self, name: str) -> str | None:
        return "Turn: a number in Home Assistant. Push: an event there."

    def turn(self, steps: int) -> None:
        if self.encoder is not None and self.controls is not None and self.controls.connected:
            self.encoder.turn(steps)
            self.owner.notify(f"{self.encoder.out.value:g}%")

    def push(self, pressed: bool) -> None:
        self.owner.ha_event("encoder_pressed" if pressed else "encoder_released")

    def ring(self) -> tuple[int, RingMode]:
        if self.encoder is None or self.controls is None or not self.controls.connected:
            return 0, RingMode.DOT
        return self.encoder.ring()


class CommandKnob(Knob):
    """
    The encoder bound to a program of your own (`encoder = { set = [...] }`): turning changes the value by its `step`,
    a push sets `push`, the ring shows it and the LCD what it is now. Also while the strip is idle. The strip owns the
    value (see `BoundParts`).
    """

    idle_too = True

    def __init__(self, owner: VolumeStrip, value: BoundValue):
        super().__init__(owner)
        self.value = value

    def describe(self, name: str) -> str | None:
        push = " Push: sets a value." if self.value.binding.push is not None else ""
        return f"Turn: a value, with a program of your own.{push}"

    def turn(self, steps: int) -> None:
        self.value.turn(steps)
        self.owner.notify(self.value.text())

    def push(self, pressed: bool) -> None:
        if pressed and self.value.binding.push is not None:
            self.value.push(pressed)
            self.owner.notify(self.value.text())

    def ring(self) -> tuple[int, RingMode]:
        return self.value.ring()
