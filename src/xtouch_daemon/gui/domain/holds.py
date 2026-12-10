"""
What holds a slot, a channel or a member of a pool, in the words and icons of the GUI (`live.messages.HoldView`):
the info bar under the strips of the device, the overview of the slots and the inspector use the same.
"""

from dataclasses import dataclass

from xtouch_daemon.live.messages import HoldReason, HoldView, Pending, SlotsState

ICONS = {
    "playing": "play",
    "paused": "pause",
    "window": "dock-window",
    "recording": "microphone",
    "process": "cog-outline",
    "person": "account-voice",
    "voice_chat": "headset",
    "device": "speaker",
    "state": "toggle-switch-outline",
    "hold": "timer-sand",
    "always": "pin-outline",
}
"""An icon (`image://icon/<name>`) for each kind of reason."""

_WORDS = {
    "playing": "plays",
    "paused": "paused",
    "window": "window",
    "recording": "records",
    "process": "runs",
    "person": "in the call",
    "voice_chat": "voice chat",
    "device": "connected",
    "state": "on",
    "hold": "stopped",
    "always": "always",
}


def reason_text(reason: HoldReason) -> str:
    """`Brave paused`, `in_call on`, `always`: the reason in two words or so."""
    word = _WORDS.get(reason.kind, reason.kind)
    return f"{reason.what} {word}" if reason.what else word


def chip(hold: HoldView | None) -> tuple[str, str]:
    """The icon and the short word of what holds it most (its first reason), ("", "") for nothing."""
    if hold is None:
        return "", ""
    if hold.reasons:
        first = hold.reasons[0]
        return ICONS.get(first.kind, ""), _WORDS.get(first.kind, first.kind)
    if hold.pending is not None:
        return ICONS["hold"], "arrives" if hold.pending.towards else "leaves"
    return "", ""


@dataclass(frozen=True)
class Countdown:
    """A timer as the GUI draws it: the share of it left, and the seconds left."""

    towards: bool
    """True: it brings something (the bar fills), False: it ends something (the bar drains)."""
    done: float
    """The share of the time that passed, 0 to 1."""
    left: float
    """Seconds left, at least 0."""


def countdown(pending: Pending | None, now: float) -> Countdown | None:
    """The timer at `now` (a Unix time), None without one."""
    if pending is None:
        return None
    total = pending.until - pending.since
    left = max(pending.until - now, 0.0)
    done = 1.0 if total <= 0 else min(max((now - pending.since) / total, 0.0), 1.0)
    return Countdown(pending.towards, done, left)


def hold_of(slots: SlotsState, subject: str) -> HoldView | None:
    """The hold of a channel or a member by its name, None for one the daemon tells nothing of."""
    return next((hold for hold in slots.holds if hold.subject == subject), None)


def seconds_text(seconds: float) -> str:
    """`12 s`, `3 min 5 s`: a time left, rounded up to whole seconds."""
    whole = max(int(seconds + 0.999), 0)
    if whole < 60:
        return f"{whole} s"
    minutes, rest = divmod(whole, 60)
    return f"{minutes} min {rest} s" if rest else f"{minutes} min"


def hold_tip(hold: HoldView | None, now: float) -> str:
    """The reasons of a hold, one per line, and its timer in words: the tooltip of the info bar."""
    if hold is None:
        return ""
    lines = [reason_text(reason) for reason in hold.reasons]
    timer = countdown(hold.pending, now)
    if timer is not None:
        lines.append(f"{'Arrives' if timer.towards else 'Leaves'} in {seconds_text(timer.left)}")
    return "\n".join(lines)
