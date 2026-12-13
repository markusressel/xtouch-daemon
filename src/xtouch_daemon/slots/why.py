"""
Why a slot shows what it shows, and why a channel is where it is, from the resolver's trace in the live view: the
why line of the GUI and `xtouch-daemon why`.
"""

import time
from collections.abc import Iterable

from xtouch_daemon.live.messages import HoldReason, HoldView, Pending, SlotsState, SlotView
from xtouch_daemon.slots.model import APPS, AUTO, DEVICES, PEOPLE


def why_slot(slots: SlotsState, slot: int, now: float | None = None) -> str:
    """
    `Slot 2: browser if call: doesn't hold (call is off); shows browser; browser stays: Firefox plays; leaves in
    12 s; then shows auto:app:firefox`. `now` is a Unix time (the time of the machine by default), for the timers.
    """
    view = _view(slots, slot)
    if view is None:
        return f"Slot {slot}: the daemon tells nothing about it"
    parts = list(view.why)
    if view.hold is not None:
        parts.append(hold_text(view.hold, now))
    if view.then is not None:
        parts.append(f"then shows {view.then}")
    return f"Slot {slot}: " + "; ".join(parts)


_REASONS = {
    "playing": "{} plays",
    "paused": "{} is paused",
    "window": "window {}",
    "recording": "{} records",
    "process": "{} runs",
    "person": "{} is in the voice chat",
    "voice_chat": "in the voice chat",
    "device": "{} is there",
    "state": "state {}",
    "hold": "{} stopped, and stays a while",
    "always": "always there",
}
"""How `why` says each kind of `HoldReason`."""


def reason_text(reason: HoldReason) -> str:
    return _REASONS.get(reason.kind, "{}").format(reason.what)


def pending_text(pending: Pending, now: float | None = None) -> str:
    """`leaves in 12 s`, `comes in 3 s`, `in 2 min`: the timer that runs."""
    left = pending.until - (time.time() if now is None else now)
    span = "now" if left < 0.5 else f"in {round(left)} s" if left < 120 else f"in {round(left / 60)} min"
    return f"{'comes' if pending.towards else 'leaves'} {span}"


def hold_text(hold: HoldView, now: float | None = None) -> str:
    """`telegram stays: window Telegram; leaves in 12 s`: what holds it, then the timer."""
    parts = [f"{hold.subject} {'stays' if hold.present else 'is not there'}"]
    if hold.reasons:
        parts[0] += ": " + ", ".join(reason_text(reason) for reason in hold.reasons)
    if hold.pending is not None:
        parts.append(pending_text(hold.pending, now))
    return "; ".join(parts)


_NONE_OF = {APPS: "no application", PEOPLE: "nobody", DEVICES: "no device", AUTO: "no person or application"}
"""What a pool with no member on a slot has there, by pool."""


def why_channel(slots: SlotsState, name: str, now: float | None = None) -> str:
    """
    `browser: on slot 2; not slot 8 (on slot 2 (tie, to the left))`: the slots that show a channel and why not the
    others. For a pool its members and who waits: `people: Alice on 6, Bob on 5; waiting: Carol`.
    """
    text = f"{name}: {where(slots, name)}"
    hold = next((hold for hold in slots.holds if hold.subject == name), None)
    return text if hold is None else f"{text}; {hold_text(hold, now)}"


def where(slots: SlotsState, name: str) -> str:
    """
    `why_channel` without the name: `on slot 2; not slot 8 (...)`, `Alice on 6; waiting: Carol`, `no application on
    a slot`.
    """
    if any(view.pool == name and view.channel != name for view in slots.slots) or name in slots.waiting:
        seated = [
            f"{member_name(view.member)} on {view.slot}" for view in slots.slots if view.pool == name and view.member
        ]
        waiting = slots.waiting.get(name, ())
        parts = [", ".join(seated) if seated else f"{_NONE_OF.get(name, 'nothing')} on a slot"]
        parts += [f"waiting: {', '.join(member_name(member) for member in waiting)}"] if waiting else []
        return "; ".join(parts)
    parts = [f"on slot {view.slot}" for view in slots.slots if name in (view.channel, view.member)]
    for view in slots.slots:
        if name in (view.channel, view.member):
            continue
        reasons = [_reason(line, name) for line in view.why]
        parts.extend(f"not slot {view.slot} ({reason})" for reason in reasons if reason is not None)
    return "; ".join(parts) if parts else "on no slot, and no slot asks for it"


def member_name(member: str) -> str:
    """A member of a pool by its name: `app:Spotify` is `Spotify`, `person:Alice` `Alice`."""
    kind, _, named = member.partition(":")
    return named if kind in ("app", "person", "device") and named else member


def waiting_text(pool: str, members: Iterable[str]) -> str:
    """
    What `status` and `simulate` say about the members of a pool that have no slot: every slot that names the pool
    shows something already (e.g. three inputs without a channel and one slot of `devices`). Nothing is wrong then.
    """
    names = ", ".join(member_name(member) for member in members)
    return f"No free slot of the pool {pool} for: {names} (each slot that names {pool} shows something else)"


def why(slots: SlotsState, target: str) -> str:
    """For a slot (its number), a channel or a pool (its id)."""
    return why_slot(slots, int(target)) if target.isdigit() else why_channel(slots, target)


def _view(slots: SlotsState, slot: int) -> SlotView | None:
    return next((view for view in slots.slots if view.slot == slot), None)


def _reason(line: str, name: str) -> str | None:
    """The reason of a line of the trace about the channel (`browser if call: doesn't hold (...)`), else None."""
    subject, separator, reason = line.partition(": ")
    if not separator or subject.partition(" if ")[0] != name:
        return None
    return reason
