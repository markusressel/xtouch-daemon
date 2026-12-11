"""
What other programs can tell the daemon to do (`live.Act`, `xtouch-daemon channel`), on the controllers of its channels:
the same code a button of the device runs, so the strip, Home Assistant and the switch of a card's profile (which
doesn't pause the media of browsers) stay as they are for a press. See docs/development/design/actions.md.
"""

from collections.abc import Mapping
from typing import Any

from xtouch_daemon.live.messages import Act, ChannelView, Reply
from xtouch_daemon.strips.base import StripController
from xtouch_daemon.strips.device import ChoiceStrip

CHANNEL = "channel:"
"""The prefix of a target that is a channel: `channel:main_output`."""


def act(channels: Mapping[str, StripController], request: Act) -> Reply:
    """Carries the action out, or says why not (`Reply.code`)."""
    if not request.target.startswith(CHANNEL):
        return _no("unknown_target", f"There is no target {request.target} (channel:<id>)")
    name = request.target.removeprefix(CHANNEL)
    controller = channels.get(name)
    if controller is None:
        return _no("unknown_target", f"There is no channel {name} ({', '.join(channels) or 'none'})")
    match request.action:
        case "choose":
            if not isinstance(controller, ChoiceStrip):
                return _no("unknown_action", f"{name} has no choices")
            return _choose(name, controller, request.args)
        case _:
            return _no("unknown_action", f"There is no action {request.action} (choose)")


def _choose(name: str, strip: ChoiceStrip, args: dict[str, Any]) -> Reply:
    """
    `{"choice": "Speaker"}` chooses it (a pattern's label the one of its devices chosen last), `{"step": 1}` (or -1)
    the next (previous) one there is; `"only"`: a list of choices to step through, in the order of the file.
    """
    choice, step, only = args.get("choice"), args.get("step"), args.get("only")
    if (choice is None) == (step is None) or (choice is not None and not isinstance(choice, str)):
        return _no("bad_args", "Give a choice, or a step")
    if step is not None and step not in (1, -1):
        return _no("bad_args", "The step is 1 or -1")
    if only is not None and (not isinstance(only, list) or not all(isinstance(each, str) for each in only)):
        return _no("bad_args", "only is a list of choices")
    if choice is not None:
        members = _find(strip, choice)
        if isinstance(members, Reply):
            return members
        found = strip.latest(members)
        if found is None:
            return _no("not_there", f"{choice} is not there")
        index = found
    else:
        subset: set[int] | None = None
        if only:
            subset = set()
            for each in only:
                members = _find(strip, each)
                if isinstance(members, Reply):
                    return members
                subset |= set(members)
        stepped = strip.step(1 if step == 1 else -1, None if subset is None else frozenset(subset))
        if stepped is None:
            return _no("none_there", f"None of {', '.join(only or strip.options)} is there")
        index = stepped
    data = {"channel": name, "choice": strip.options[index]}
    if strip.chosen(index):
        return Reply("act", True, f"{name}: {strip.options[index]} already", data=data)
    strip.choose(index)
    return Reply("act", True, f"{name}: {strip.options[index]}", data=data)


def _find(strip: ChoiceStrip, choice: str) -> tuple[int, ...] | Reply:
    """The choices of a name (see `ChoiceStrip.members`): a pattern's label stands for all of its devices."""
    members = strip.members(choice)
    if members is None:
        return _no("unknown_choice", f"There is no choice {choice} ({', '.join(strip.options)})")
    return members


def _no(code: str, message: str) -> Reply:
    return Reply("act", False, message, code=code)


def channel_views(channels: Mapping[str, StripController]) -> tuple[ChannelView, ...]:
    """The channels for the snapshot of the live view, with their choices."""
    return tuple(_view(name, controller) for name, controller in channels.items())


def _view(name: str, controller: StripController) -> ChannelView:
    if not isinstance(controller, ChoiceStrip):
        return ChannelView(name)
    return ChannelView(
        name,
        controller.options,
        tuple(controller.options[index] for index in controller.available),
        None if controller.choice is None else controller.options[controller.choice],
        controller.choosing,
    )
