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
    "always": "available",
}


_TEXTS = {
    "always": "Always available: shows while no candidate above it holds",
}
"""The longer text of a kind whose short word alone would mislead: `always` keeps a channel there, not on its slot."""


def reason_text(reason: HoldReason) -> str:
    """`Brave paused`, `in_call on`, `Always available: ...`: the reason in a few words."""
    if reason.kind in _TEXTS:
        return _TEXTS[reason.kind]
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


def span(seconds: float) -> str:
    """`12 s`, `1 min 5 s`, `2 h 3 min`: a time left, rounded up to the second."""
    whole = max(int(seconds) + (seconds % 1 > 0), 0)
    if whole < 60:
        return f"{whole} s"
    minutes, rest = divmod(whole, 60)
    if minutes < 60:
        return f"{minutes} min {rest} s" if rest else f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if minutes else f"{hours} h"


def member_name(subject: str) -> str:
    """`Telegram` for `app:Telegram`, `Alice` for `person:Alice`; a channel stays as it is."""
    head, sep, tail = subject.partition(":")
    return tail if sep and head in ("app", "person") else subject


def stopped_by(hold: HoldView) -> str:
    """What made it stop, for a note in brackets: `window hidden`; the first reason's words without one."""
    for reason in hold.reasons:
        if reason.kind == "hold" and reason.what:
            return reason.what
    return reason_text(hold.reasons[0]) if hold.reasons else ""


def timer_words(hold: HoldView, now: float) -> str:
    """`leaves in 12 s if nothing changes`, `arrives in 3 s if nothing changes`; empty without a timer."""
    timer = countdown(hold.pending, now)
    if timer is None:
        return ""
    return f"{'arrives' if timer.towards else 'leaves'} in {span(timer.left)} if nothing changes"


@dataclass(frozen=True)
class Upcoming:
    """A running timer as a line of "Coming up"."""

    key: str
    """Stable while the timer runs: its subject, or `state:<name>`."""
    text: str
    pending: Pending
    left: float


def _slot_of(slots: SlotsState) -> dict[str, int]:
    return {view.hold.subject: view.slot for view in slots.slots if view.hold is not None}


def upcoming(slots: SlotsState, now: float) -> list[Upcoming]:
    """
    Every timer that runs, soonest first: those of channels and members (`telegram leaves slot 3 in 12 s (window
    hidden)`, `Spotify waits for a slot`) and the `delay_on`/`delay_off` of states (`gaming turns off in 4 s`).
    """
    on_slot = _slot_of(slots)
    holds = {hold.subject: hold for hold in slots.holds}
    for view in slots.slots:
        if view.hold is not None:
            holds.setdefault(view.hold.subject, view.hold)
    found: list[Upcoming] = []
    for subject, hold in holds.items():
        timer = countdown(hold.pending, now)
        if hold.pending is None or timer is None:
            continue
        name = member_name(subject)
        in_time = f"in {span(timer.left)}"
        slot = on_slot.get(subject)
        if slot is not None:
            text = f"{name} {'arrives on' if timer.towards else 'leaves'} slot {slot} {in_time}"
        elif timer.towards:
            text = f"{name} arrives {in_time}"
        elif hold.present:
            text = f"{name} waits for a slot, gone {in_time}"
        else:
            text = f"{name} leaves {in_time}"
        note = stopped_by(hold) if not timer.towards else ""
        found.append(Upcoming(subject, f"{text} ({note})" if note else text, hold.pending, timer.left))
    for state in slots.states:
        timer = countdown(state.pending, now)
        if state.pending is None or timer is None:
            continue
        text = f"{state.name} turns {'on' if timer.towards else 'off'} in {span(timer.left)}"
        found.append(Upcoming(f"state:{state.name}", text, state.pending, timer.left))
    return sorted(found, key=lambda item: (item.left, item.key))


def hold_tip(hold: HoldView | None, now: float) -> str:
    """The reasons of a hold, one per line, and its timer in words: the tooltip of the info bar."""
    if hold is None:
        return ""
    lines = [reason_text(reason) for reason in hold.reasons]
    timer = countdown(hold.pending, now)
    if timer is not None:
        lines.append(f"{'Arrives' if timer.towards else 'Leaves'} in {span(timer.left)}")
    return "\n".join(lines)
