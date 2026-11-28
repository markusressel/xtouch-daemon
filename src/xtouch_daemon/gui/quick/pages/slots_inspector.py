"""
What the inspector of the page Slots shows, as plain data for QML. No Qt here: the backend (`slots.py`) keeps the
result in `SlotsPage.inspector`, the tests read it directly.

The inspector map is complete: every key QML reads is always there (`BLANK`), so QML needs no guard for a missing key.
Keys that only combine others (`statusVisible`, `hasPlace`, `hasProblem`) are worked out here too (see `finished`),
because the rules of what shows are not for QML to decide.
"""

from typing import Any

from xtouch_daemon.gui.domain.channels import CHANNEL_TYPES, uses
from xtouch_daemon.gui.domain.places import Origin, Source, origin
from xtouch_daemon.gui.domain.slot_stacks import (
    EMPTY,
    Row,
    choice_groups,
    place_options,
    pool_kind,
    pool_strip,
    pool_text,
    targets,
)
from xtouch_daemon.gui.domain.slots_document import Validation
from xtouch_daemon.gui.quick.pages.slots_controls import link
from xtouch_daemon.gui.quick.pages.slots_data import hint_text, rich_lines
from xtouch_daemon.live.messages import SlotsState
from xtouch_daemon.slots.model import BUILT_IN, DEFAULT
from xtouch_daemon.slots.why import where

SHOWS_HELP = (
    "What the slot shows while this candidate wins: a channel, a pool (`apps`, `people`, `auto`, ...) or `-` for a "
    "dark strip. A pool with none left for the slot leaves it to the candidate below (a pool or `-`)."
)
"""The help under Shows (see Writing help in `AGENTS.md`)."""
WHEN_HELP = (
    "The slot shows this candidate while the condition holds and no candidate above it does. Empty means always. "
    "It takes states, modes, `present`, `and`, `or`, `not` and parentheses, e.g. `call and not gaming`."
)
"""The help under When."""
SHOWS_TIP = "A channel, a pool (auto) or - for nothing"
"""The tooltip of the field Shows, as plain text (a tooltip shows no backticks)."""

NO_PLACE: dict[str, Any] = {
    "title": "",
    "parts": "",
    "button": "",
    "form": False,
    "strip": "",
    "allowed": [],
    "pick": False,
    "key": "",
}
"""The place of a slot with no candidate picked, or with nothing to say about where its look comes from."""
BLANK: dict[str, Any] = {
    "mode": "overview",
    "title": "",
    "hasCandidate": False,
    "candidateTitle": "",
    "removeTip": "",
    "whyLive": False,
    "whyHeading": "",
    "whyEmpty": "",
    "whyTone": "neutral",
    "hint": "",
    "channel": "",
    "shows": "",
    "showTip": SHOWS_TIP,
    "showChoices": [],
    "showHelp": "",
    "when": "",
    "whenHelp": "",
    "conditionStates": [],
    "conditionTargets": [],
    "place": NO_PLACE,
    "problem": "",
    "statusVisible": False,
    "hasPlace": False,
    "hasProblem": False,
}
"""Every key of the inspector with the value it has while nothing says otherwise."""


def candidate_heading(picked: int | None, stack: list[Row]) -> dict[str, str]:
    """The heading of the candidate picked in the inspector, and the tooltip of its Remove (which one goes)."""
    if picked is None or picked >= len(stack):
        return {"candidateTitle": "", "removeTip": ""}
    return {
        "candidateTitle": f"Candidate {picked + 1}",
        "removeTip": f"Remove candidate {picked + 1} ({stack[picked].show}) from the slot (Del)",
    }


def finished(info: dict[str, Any]) -> dict[str, Any]:
    """`info` with the keys it did not tell, and the keys that follow from the others (see the module)."""
    full = {**BLANK, **info}
    full["statusVisible"] = bool(full["whyLive"] or full["channel"] or full["hint"])
    full["hasPlace"] = bool(full["place"]["title"])
    full["hasProblem"] = bool(full["problem"])
    return full


def why_info(live: SlotsState | None, steps_empty: bool, slot: int, heading: str, tone: str) -> dict[str, Any]:
    """Why the slot shows what it shows (the steps are a model of their own); only with a daemon."""
    return {
        "whyLive": live is not None,
        "whyHeading": heading,
        "whyEmpty": f"The daemon tells nothing about slot {slot}." if steps_empty else "",
        "whyTone": tone,
    }


def hint_info(slot: int, stack: list[Row], candidate: int | None, end: bool, dark: bool) -> dict[str, Any]:
    """What to do next, by what is picked."""
    return {"hint": rich_lines(hint_text(slot, stack, candidate, end, dark))}


def channel_why(slots: SlotsState | None, name: str) -> str:
    """Where `name` shows now (or would, in a what-if) as a sentence on a line of its own; empty without a daemon."""
    if slots is None:
        return ""
    # the sentence before it names the channel or pool already, the box says whether it is now or what if
    now = where(slots, name)
    return f"\n{now[:1].upper()}{now[1:]}."


def candidate_info(
    values: dict[str, Any], channel: object, slot: int, candidate: Row, shown: SlotsState | None
) -> tuple[dict[str, Any], Origin | None]:
    """
    What the inspector says of a candidate: the field Shows and its choices, When, where the channel is used and the
    place it takes its look from; and that place (None for none).
    """
    groups: list[dict[str, Any]] = []
    for title, names in choice_groups(values):
        if title and names:
            groups.append({"text": title, "header": True})
        groups.extend({"text": name, "header": False} for name in names)
    if isinstance(channel, dict):
        kind = CHANNEL_TYPES.get(str(channel.get("type")))  # pyright: ignore[reportUnknownMemberType, reportUnknownArgumentType]
        elsewhere = [use for use in uses(values, candidate.show) if use != f"slot {slot}"]
        text = (
            f"Channel {candidate.show} ({kind.title if kind else '?'}). "
            + (f"Also used in: {', '.join(elsewhere)}." if elsewhere else "Used nowhere else.")
            + channel_why(shown, candidate.show)
        )
        strip = kind.strip if kind else None
    else:
        text = (
            "Nothing: the strip is dark."
            if candidate.show == EMPTY
            else pool_text(values, candidate.show) + channel_why(shown, candidate.show)
        )
        strip = pool_strip(candidate.show, values)
    place = origin(values, candidate.show)
    info: dict[str, Any] = {
        "shows": candidate.show,
        "when": candidate.when,
        "showChoices": groups,
        "showHelp": link(SHOWS_HELP, "slots"),
        "whenHelp": link(WHEN_HELP, "conditions"),
        "channel": rich_lines(text),
        "conditionStates": [*values.get("state", {}), DEFAULT],
        "conditionTargets": targets(values),
    }
    if place is not None:
        own = pool_kind(values, candidate.show) == "apps" and candidate.show not in BUILT_IN
        allowed = sorted(place_options(candidate.show, values))
        info["place"] = {
            "title": f"Look in slot {slot}",
            "parts": link(place.parts, "slots"),
            "button": "Edit the channel" if place.source is Source.CHANNEL else "Edit the pool",
            # the channels of a pool of channels bring their own look: its place has none
            "form": strip is not None and place.source is not Source.CHANNELS,
            "strip": strip or "",
            "allowed": allowed,
            "pick": not own,
            "key": f"{strip}:{int(not own)}:{','.join(allowed)}",
        }
    return info, place


def problem_text(validation: Validation, slot: int, candidate: int | None, place: dict[str, Any]) -> str:
    """The problems that belong to no option row of the place (those show on their rows)."""
    if slot == 0:
        return ""
    if candidate is None:
        return "\n".join(str(problem) for problem in validation.at("slots", str(slot)))
    here = validation.at("slots", str(slot), candidate)
    names = set(place["allowed"]) if place["form"] else set()
    return "\n".join(problem.message for problem in here if problem.path[3:4] not in [(name,) for name in names])
