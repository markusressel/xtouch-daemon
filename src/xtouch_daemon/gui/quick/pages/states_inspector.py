"""
What the right of the page States shows of the state picked, as plain data for QML (no Qt here): the inspector, what
the daemon says about the state (`live_info`) and the question about switching between sources and a condition.
Every dict has all its keys, with an empty value for what is not there, so QML needs no guards.
"""

from collections.abc import Collection, Mapping
from html import escape
from typing import Any

from xtouch_daemon.gui.domain.slots_document import Validation
from xtouch_daemon.gui.domain.states import describe_live, live_state, state_uses
from xtouch_daemon.gui.quick.pages.states_data import (
    DELAYS,
    EMPTY,
    KIND_HELP,
    MODE_ONLY,
    NO_SOURCES,
    NOT_USED,
    ON_WHILE_HELP,
    SOME_SOURCES,
    SOURCES,
    WHEN_HELP,
    is_set,
    override_segments,
    segments,
)
from xtouch_daemon.live.messages import Snapshot
from xtouch_daemon.slots.model import DEFAULT

NO_STATE: dict[str, Any] = {
    "empty": True,
    "emptyText": EMPTY,
    "name": "",
    "mode": False,
    "title": "",
    "where": [],
    "none": NOT_USED,
    "kind": [],
    "kindHelp": KIND_HELP,
    "onWhile": [],
    "onWhileHelp": ON_WHILE_HELP,
    "composed": False,
    "sourcesHint": "",
    "canAddSource": False,
    "when": "",
    "whenStates": [],
    "whenError": "",
    "whenHelp": WHEN_HELP,
    "delaysOpen": False,
    "problem": "",
}
"""The inspector while no state is picked."""
NO_LIVE: dict[str, Any] = {"text": "", "segments": [], "history": [], "hasHistory": False}
"""What the daemon says while no state is picked."""
NO_QUESTION: dict[str, Any] = {"open": False, "title": "", "text": "", "accept": "Remove and switch"}
"""The question while there is none."""


def rest_problems(validation: Validation, name: str) -> str:
    """The problems of the state that no row shows: its whole, or an option the model doesn't know."""
    names = {*MODE_ONLY, *SOURCES, *DELAYS, "when", "mode"}
    found = [
        problem.message if len(problem.path) == 2 else str(problem)
        for problem in validation.at("state", name)
        if len(problem.path) == 2 or problem.path[2] not in names
    ]
    return "\n".join(found)


def inspector_info(
    name: str | None,
    states: Mapping[str, Any],
    values: Mapping[str, Any],
    validation: Validation,
    *,
    added: Collection[str],
    composed: bool,
    delays_open: bool,
) -> dict[str, Any]:
    """The state `name` (None for none): its title, where it is used, how its form is arranged (`added` sources
    without a value yet, `composed`: a condition was chosen without a text, `delays_open`)."""
    if name is None:
        return dict(NO_STATE)
    state = states.get(name)
    state = state if isinstance(state, dict) else {}
    mode = bool(state.get("mode"))
    composed = "when" in state or composed
    shown = [source for source in SOURCES if is_set(state.get(source)) or source in added]
    others = [other for other in states if other != name]
    when = [problem.message for problem in validation.at("state", name, "when")]
    return {
        **NO_STATE,
        "empty": False,
        "name": name,
        "mode": mode,
        "title": "Mode" if mode else "State",
        "where": list(state_uses(values, name)),
        "kind": segments((("state", "State"), ("mode", "Mode")), "mode" if mode else "state"),
        "onWhile": segments(
            (("sources", "Sources"), ("condition", "Condition")), "condition" if composed else "sources"
        ),
        "composed": composed,
        "sourcesHint": SOME_SOURCES if shown else NO_SOURCES,
        "canAddSource": len(shown) < len(SOURCES),
        "when": str(state.get("when") or ""),
        "whenStates": [*others, DEFAULT],
        "whenError": "\n".join(when),
        "delaysOpen": delays_open,
        "problem": rest_problems(validation, name),
    }


def live_info(snapshot: Snapshot | None, name: str | None, mode: bool) -> dict[str, Any]:
    """What the daemon says about the state, and its override (of a mode: whether it was picked by hand)."""
    if name is None:
        return dict(NO_LIVE)
    state = live_state(snapshot, name)
    picked = snapshot.slots.mode_pick if snapshot is not None and snapshot.slots is not None else None
    return {
        "text": describe_live(state),
        "segments": override_segments(mode, name, state, picked),
        "history": [[at, on] for at, on in state.history] if state is not None else [],
        "hasHistory": state is not None and bool(state.history),
    }


def switch_question(composed: bool, state: Mapping[str, Any], dropped: list[str]) -> dict[str, Any]:
    """The question: a state is on by sources or by a condition, so what the state had the other way goes."""
    if composed:
        items = "".join(f"<li>{escape(SOURCES[source])}</li>" for source in dropped)
        return {
            **NO_QUESTION,
            "open": True,
            "title": "Condition instead of sources",
            "text": "A state follows its sources or a condition, not both. "
            f"A condition removes its sources:<ul>{items}</ul>",
        }
    return {
        **NO_QUESTION,
        "open": True,
        "title": "Sources instead of a condition",
        "text": "A state follows its sources or a condition, not both. Sources remove its condition "
        f"<code>{escape(str(state['when']))}</code>.",
    }
