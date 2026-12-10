"""
When the press and the hold of a button act, for every strip whose buttons do what their `press` and `hold` say
(`VolumeStrip`, `CustomStrip`): one rule, in one place.

A press acts at once, on the way down, unless something else may still take the button: its `hold` (which acts once
the button is down for HOLD_TIME), or the chord of Solo buttons (the desk says so: `contested`). Then the press waits
and acts when the button is let go, and not at all once the hold acted or the chord took the button (`cancel()`). An
action that lasts while the button is held (`WHILE_HELD`: `talk`, `mute_others`, `homeassistant`) starts on the way
down and ends on the way up; the configuration gives those no hold.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass

from xtouch_daemon.config.buttons import HOLD_TIME, WHILE_HELD, Action, ButtonSetup
from xtouch_daemon.hardware.protocol import Button

type Act = Callable[[Button, Action, bool], None]
"""Does an action of a button: once (`True`), or for an action that lasts while held its start and its end."""


@dataclass
class _Waiting:
    setup: ButtonSetup
    hold: asyncio.TimerHandle | None
    """The timer of the hold; None for a button without one (only the chord may still take it)."""


def lasts(action: Action) -> bool:
    """Whether an action lasts while the button is held (`WHILE_HELD`)."""
    return isinstance(action, str) and action in WHILE_HELD


class Presses:
    """The buttons of one strip, between down and up (see the module): `act` does what they do."""

    def __init__(self, act: Act) -> None:
        self._act = act
        self._waiting: dict[Button, _Waiting] = {}
        """The buttons down whose press waits: for their hold, or for the chord."""
        self._acting: dict[Button, Action] = {}
        """The buttons down whose action lasts until they are let go."""

    def down(self, button: Button, setup: ButtonSetup, contested: bool = False) -> None:
        """The button went down; `contested`: the chord may still take it."""
        self._stop_waiting(button)
        if lasts(setup.press) or (setup.hold == "off" and not contested):
            self._start(button, setup.press)
            return
        timer = asyncio.get_running_loop().call_later(HOLD_TIME, self._held, button) if setup.hold != "off" else None
        self._waiting[button] = _Waiting(setup, timer)

    def up(self, button: Button) -> None:
        """The button was let go: a press that waited acts now; an action that lasted ends."""
        waiting = self._stop_waiting(button)
        if waiting is not None:
            self._start(button, waiting.setup.press)
        self._end(button)

    def acting(self, button: Button) -> bool:
        """Whether the button's action lasts now (it is held)."""
        return button in self._acting

    def cancel(self, button: Button) -> None:
        """Something else took the button (the chord): what waits never acts, what lasts ends."""
        self._stop_waiting(button)
        self._end(button)

    def close(self) -> None:
        for button in list(self._waiting):
            self._stop_waiting(button)
        for button in list(self._acting):
            self._end(button)

    def _stop_waiting(self, button: Button) -> _Waiting | None:
        waiting = self._waiting.pop(button, None)
        if waiting is not None and waiting.hold is not None:
            waiting.hold.cancel()
        return waiting

    def _held(self, button: Button) -> None:
        waiting = self._waiting.pop(button)
        self._start(button, waiting.setup.hold)

    def _start(self, button: Button, action: Action) -> None:
        if lasts(action):
            self._acting[button] = action
        self._act(button, action, True)

    def _end(self, button: Button) -> None:
        action = self._acting.pop(button, None)
        if action is not None:
            self._act(button, action, False)
