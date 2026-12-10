"""
What holds the slots, as plain data for QML: the chip and the timer of a line of the overview, the lines of "Coming up"
and the block "Holds" of the inspector. No Qt here. Every key QML reads is always there.
"""

from typing import Any

from xtouch_daemon.gui.domain.holds import ICONS, chip, countdown, reason_text, span, timer_words, upcoming
from xtouch_daemon.live.messages import Pending, SlotsState, SlotView

NO_TIMER: dict[str, Any] = {"on": False, "towards": False, "done": 0.0, "left": 0.0, "text": "", "run": ""}
"""The timer of what has none."""
NO_HOLD: dict[str, Any] = {"holdShown": False, "holdTimer": NO_TIMER, "holdWords": "", "holdThen": ""}
"""The block "Holds" of the inspector while there is nothing to show."""


def timer_row(pending: Pending | None, now: float) -> dict[str, Any]:
    """
    A timer for the bar: `done` (0 to 1) and `left` (seconds) at `now`, `text` the time left, `run` the same as long
    as it is the same timer (a bar that runs restarts only when it changes).
    """
    timer = countdown(pending, now)
    if pending is None or timer is None:
        return NO_TIMER
    return {
        "on": True,
        "towards": timer.towards,
        "done": timer.done,
        "left": timer.left,
        "text": span(timer.left),
        "run": f"{pending.since}:{pending.until}",
    }


def line_hold(view: SlotView | None, now: float) -> dict[str, Any]:
    """
    The chip and the timer of a line of the overview. The line has room: the chip names what holds the slot
    (`Speaker connected`, `Brave plays`), not only the word of the info bar.
    """
    hold = view.hold if view is not None else None
    icon, word = chip(hold)
    if hold is not None and hold.reasons:
        word = ", ".join(reason_text(reason) for reason in hold.reasons)
    return {"chipIcon": icon, "chipText": word, "timer": timer_row(hold.pending if hold else None, now)}


def coming_up(slots: SlotsState | None, now: float) -> list[tuple[str, dict[str, Any]]]:
    """The lines of "Coming up", soonest first, keyed by their timer."""
    if slots is None:
        return []
    return [(item.key, {"text": item.text, "timer": timer_row(item.pending, now)}) for item in upcoming(slots, now)]


def hold_info(view: SlotView | None, now: float) -> tuple[dict[str, Any], list[tuple[str, dict[str, Any]]]]:
    """
    The block "Holds" of what the slot shows (its words and timer for the inspector, and its reasons as the lines of
    a list): nothing without a daemon that tells it.
    """
    hold = view.hold if view is not None else None
    if view is None or hold is None or not (hold.reasons or hold.pending or view.then):
        return NO_HOLD, []
    lines = [
        (f"{index}:{reason.kind}:{reason.what}", {"icon": ICONS.get(reason.kind, ""), "text": reason_text(reason)})
        for index, reason in enumerate(hold.reasons)
    ]
    info = {
        "holdShown": True,
        "holdTimer": timer_row(hold.pending, now),
        "holdWords": timer_words(hold, now),
        "holdThen": f"Then: {view.then}" if view.then else "",
    }
    return info, lines
