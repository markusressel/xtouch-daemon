"""
Sleep: the strips of the control surface go dark (LCDs, their backlight, LEDs, rings and meters off) while their faders
stay where their values put them, and follow them. Waking up shows everything again at once, with no fader to move.

A hand on a sleeping strip wakes it, as `wake` says: the strip alone for `peek` seconds after the last touch
(`strip`), the whole control surface (`all`), or nothing (`none`, the controls work in the dark). The press of a button
or the encoder and the turn of the encoder that wake a strip do nothing else (and the release of that press neither):
in the dark, the hand can't see what it presses. A fader works at once: it moves under the hand anyway.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING

from xtouch_daemon.config.values import SleepWake
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Button

if TYPE_CHECKING:
    from xtouch_daemon.hardware.surface import Surface

_LOGGER = logging.getLogger(__name__)

type Key = tuple[int, Button | None]
"""A button of a strip (from 0), None for the encoder's push."""


class Sleep:
    """
    The sleep of the strips of a surface. `set()` puts them to sleep or wakes them; `takes()` sees each event of a
    hand first and wakes what it touches. `on_change` is called whenever a strip went dark or lit up, and when sleep
    started or ended.
    """

    def __init__(self, surface: Surface):
        self.surface = surface
        self.asleep = False
        self.wake: SleepWake = "strip"
        """What a hand on a sleeping strip wakes (`[device] sleep_wake`)."""
        self.peek = 5.0
        """Seconds a strip a hand woke stays lit after the last touch (`[device] sleep_peek`)."""
        self.on_change: Callable[[], None] = lambda: None
        self._peeking: dict[int, asyncio.TimerHandle] = {}
        """The strips (from 0) a hand woke, with the timer that puts each to sleep again."""
        self._swallowed: set[Key] = set()
        """The presses that only woke a strip: their release goes nowhere either."""

    @property
    def peeking(self) -> frozenset[int]:
        """The strips (from 0) a hand woke while the control surface sleeps."""
        return frozenset(self._peeking)

    def set(self, asleep: bool) -> bool:
        """Puts all strips to sleep, or wakes them all; False if they were so already."""
        if asleep == self.asleep:
            return False
        self.asleep = asleep
        for timer in self._peeking.values():
            timer.cancel()
        self._peeking.clear()
        for strip in self.surface.strips:
            strip.set_dark(asleep)
        _LOGGER.info("Sleeping" if asleep else "Awake")
        self.on_change()
        return True

    def takes(self, event: protocol.StripEvent) -> bool:
        """
        Sees an event of a hand before the strips get it: wakes what it touches. True if it only woke a strip (or is
        the release of such a press): it goes no further.
        """
        if self.surface.lent is not None:
            # a test has the device: its strips are lit
            return False
        key = _key(event)
        if key is not None and not _down(event) and key in self._swallowed:
            self._swallowed.discard(key)
            return True
        if not self.asleep or self.wake == "none":
            return False
        index = event.strip
        if index in self._peeking:
            self._keep_lit(index)
            return False
        if isinstance(event, protocol.FaderMoved) or not _down(event):
            return False
        if self.wake == "all":
            self.set(False)
        else:
            self.surface.strips[index].set_dark(False)
            self._keep_lit(index)
            self.on_change()
        if isinstance(event, protocol.FaderTouched):
            return False
        if key is not None:
            self._swallowed.add(key)
        return True

    def _keep_lit(self, index: int) -> None:
        """A hand on a strip it woke: it stays lit for `peek` seconds more."""
        if (timer := self._peeking.get(index)) is not None:
            timer.cancel()
        self._peeking[index] = asyncio.get_running_loop().call_later(self.peek, self._expire, index)

    def _expire(self, index: int) -> None:
        if self.surface.strips[index].touched:
            # a finger is still on its fader
            self._keep_lit(index)
            return
        del self._peeking[index]
        self.surface.strips[index].set_dark(True)
        self.on_change()


def _key(event: protocol.StripEvent) -> Key | None:
    match event:
        case protocol.ButtonPressed(strip=strip, button=button):
            return strip, button
        case protocol.EncoderPressed(strip=strip):
            return strip, None
        case _:
            return None


def _down(event: protocol.StripEvent) -> bool:
    """Whether the event starts something: a press, a touch, a turn (not a release)."""
    match event:
        case protocol.ButtonPressed(pressed=pressed) | protocol.EncoderPressed(pressed=pressed):
            return pressed
        case protocol.FaderTouched(touched=touched):
            return touched
        case _:
            return True
