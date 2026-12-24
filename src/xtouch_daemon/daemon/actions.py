"""
What other programs can tell the daemon to do (`live.Act`, `xtouch-daemon channel`), on the controllers of its channels:
the same code a button of the device runs, so the strip, Home Assistant and the switch of a card's profile (which
doesn't pause the media of browsers) stay as they are for a press. See docs/development/design/actions.md.
"""

from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import Any, get_args

from xtouch_daemon.audio.model import Direction
from xtouch_daemon.config.loudness import Profile
from xtouch_daemon.hardware.protocol import Color, Led
from xtouch_daemon.live.messages import Act, ButtonView, ChannelView, Reply
from xtouch_daemon.strips.apps import AppStrip
from xtouch_daemon.strips.base import StripController, VolumeStrip
from xtouch_daemon.strips.custom import CustomStrip
from xtouch_daemon.strips.describe import button_text
from xtouch_daemon.strips.device import ChoiceStrip, DeviceStrip

CHANNEL = "channel:"
"""The prefix of a target that is a channel: `channel:main_output`."""
ACTIONS = ("choose", "volume", "mute", "loudness", "loudness_profile", "value", "press")
"""The actions on a channel."""
PROFILES: tuple[Profile, ...] = get_args(Profile)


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
        case "volume" | "mute":
            if not isinstance(controller, VolumeStrip):
                return _no("unknown_action", f"{name} has no volume")
            return (_volume if request.action == "volume" else _mute)(name, controller, request.args)
        case "loudness" | "loudness_profile":
            if not isinstance(controller, AppStrip) or controller.filters is None:
                return _no("unknown_action", f"{name} has no even loudness")
            return (_loudness if request.action == "loudness" else _profile)(name, controller, request.args)
        case "value" | "press":
            if not isinstance(controller, CustomStrip):
                return _no("unknown_action", f"{name} is no custom channel")
            return (_value if request.action == "value" else _press)(name, controller, request.args)
        case _:
            return _no("unknown_action", f"There is no action {request.action} ({', '.join(ACTIONS)})")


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


def _volume(name: str, strip: VolumeStrip, args: dict[str, Any]) -> Reply:
    """`{"volume": 40}` sets it, `{"delta": -5}` changes it, in percent, within the range of the fader."""
    volume, delta = args.get("volume"), args.get("delta")
    if (volume is None) == (delta is None) or not all(each is None or _whole(each) for each in (volume, delta)):
        return _no("bad_args", "Give a volume, or a delta (whole percent)")
    current = strip.volume
    if current is None or not strip.accepts_input():
        return _no("idle", f"{name} is idle: it has no volume to set")
    done = strip.move_volume(volume if volume is not None else current + (delta or 0))
    return Reply("act", True, f"{name}: {done}%", data={"channel": name, "volume": done})


def _mute(name: str, strip: VolumeStrip, args: dict[str, Any]) -> Reply:
    """`{"muted": true}` mutes, `{"muted": false}` unmutes, `{"toggle": true}` does what Mute does."""
    muted = _switch(args, "muted")
    if muted is None:
        return _no("bad_args", "Give muted (true or false), or toggle (true)")
    current = strip.muted
    if current is None or not strip.accepts_input():
        return _no("idle", f"{name} is idle: it has nothing to mute")
    wanted = not current if muted == "toggle" else muted is True
    said = "muted" if wanted else "unmuted"
    data = {"channel": name, "muted": wanted}
    if wanted == current:
        return Reply("act", True, f"{name}: {said} already", data=data)
    strip.set_mute(wanted)
    return Reply("act", True, f"{name}: {said}", data=data)


def _value(name: str, strip: CustomStrip, args: dict[str, Any]) -> Reply:
    """`{"value": 0.7}` sets the value of a custom channel as its fader does, in its units, within its range."""
    value = args.get("value")
    if not isinstance(value, int | float) or isinstance(value, bool):
        return _no("bad_args", "Give a value (a number)")
    bound = strip.set_value(float(value))
    if bound is None:
        return _no("idle", f"{name} has no value to set now")
    return Reply("act", True, f"{name}: {bound.text()}", data={"channel": name, "value": bound.value})


def _press(name: str, strip: CustomStrip, args: dict[str, Any]) -> Reply:
    """`{"button": "mute"}` does what a press of the button of the strip does."""
    button = args.get("button")
    if not isinstance(button, str):
        return _no("bad_args", "Give a button (select, rec, solo or mute)")
    if not strip.press(button):
        return _no("unknown_action", f"A press of {button} does nothing on {name}")
    return Reply("act", True, f"{name}: {button}", data={"channel": name, "button": button})


def _loudness(name: str, strip: AppStrip, args: dict[str, Any]) -> Reply:
    """`{"on": true}` switches even loudness on, `{"on": false}` off, `{"toggle": true}` as the button does."""
    on = _switch(args, "on")
    if on is None:
        return _no("bad_args", "Give on (true or false), or toggle (true)")
    filters, channel = strip.filters, strip.loudness
    assert filters is not None, "the channel has even loudness"
    assert channel is not None, "even loudness has a channel"
    already = on == filters.is_on(channel)
    if not already:
        strip.do("loudness")
    now, profile = filters.is_on(channel), filters.profile(channel)
    said = f"{name}: even loudness {f'on, {profile}' if now else 'off'}{' already' if already else ''}"
    return Reply("act", True, said, data={"channel": name, "loudness": now, "profile": profile})


def _profile(name: str, strip: AppStrip, args: dict[str, Any]) -> Reply:
    """`{"profile": "movies"}` gives even loudness that profile, `{"step": 1}` the next one, as the button does."""
    profile, step = args.get("profile"), args.get("step")
    if (profile is None) == (step is None) or (step is not None and (not _whole(step) or step != 1)):
        return _no("bad_args", "Give a profile, or a step of 1")
    filters, channel = strip.filters, strip.loudness
    assert filters is not None, "the channel has even loudness"
    assert channel is not None, "even loudness has a channel"
    if step is not None:
        strip.do("loudness_profile")
    elif profile not in PROFILES:
        return _no("bad_args", f"There is no profile {profile} ({', '.join(PROFILES)})")
    elif profile == filters.profile(channel):
        return Reply("act", True, f"{name}: {profile} already", data={"channel": name, "profile": profile})
    else:
        strip.set_loudness_profile(profile)
    now = filters.profile(channel)
    return Reply("act", True, f"{name}: {now}", data={"channel": name, "profile": now})


def _whole(value: object) -> bool:
    """Whether a value of JSON is a whole number (true and false are not)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _switch(args: dict[str, Any], key: str) -> bool | str | None:
    """`{key: true/false}` its value, `{"toggle": true}` "toggle"; None for anything else."""
    value, toggle = args.get(key), args.get("toggle")
    if (value is None) == (toggle is None):
        return None
    if toggle is not None:
        return "toggle" if toggle is True else None
    return value if isinstance(value, bool) else None


def _find(strip: ChoiceStrip, choice: str) -> tuple[int, ...] | Reply:
    """The choices of a name (see `ChoiceStrip.members`): a pattern's label stands for all of its devices."""
    members = strip.members(choice)
    if members is None:
        return _no("unknown_choice", f"There is no choice {choice} ({', '.join(strip.options)})")
    return members


def _no(code: str, message: str) -> Reply:
    return Reply("act", False, message, code=code)


def channel_views(
    channels: Mapping[str, StripController],
    kinds: Mapping[str, str],
    boost: Callable[[Direction, str], float | None] = lambda direction, name: None,
) -> tuple[ChannelView, ...]:
    """
    The channels for the snapshot of the live view: their choices, volume, mute, even loudness and the boost of their
    device (`boost` tells the decibels of the boost of a device that runs).
    """
    return tuple(_view(name, controller, kinds.get(name, ""), boost) for name, controller in channels.items())


def _view(
    name: str, controller: StripController, kind: str, boost: Callable[[Direction, str], float | None]
) -> ChannelView:
    choices: tuple[str, ...] = ()
    available: tuple[str, ...] = ()
    choice: str | None = None
    choice_devices: tuple[str, ...] = ()
    choice_patterns: tuple[str, ...] = ()
    choice_long_labels: tuple[str, ...] = ()
    choice_ports: tuple[str, ...] = ()
    if isinstance(controller, ChoiceStrip):
        choices = controller.options
        available = tuple(controller.options[index] for index in controller.available)
        choice = None if controller.choice is None else controller.options[controller.choice]
        choice_devices = controller.choice_devices
        choice_patterns = tuple(each.device for each in controller.choices)
        choice_long_labels = tuple(each.long_label or "" for each in controller.choices)
        choice_ports = controller.choice_ports
    volume: int | None = None
    muted: bool | None = None
    bottom, top = ChannelView.min_volume, ChannelView.max_volume
    if isinstance(controller, VolumeStrip):
        label, color = controller.label, controller.color_name
        long_label = controller.long_label()
        volume, muted = controller.volume, controller.muted
        bottom, top = controller.volume_range()
    else:
        label, color = controller.look.label or "", _color_name(controller.color)
        long_label = controller.look.long_label or label
    devices = (controller.device.name,) if isinstance(controller, DeviceStrip) and controller.device is not None else ()
    streams: tuple[int, ...] = ()
    loudness: bool | None = None
    profile: str | None = None
    if isinstance(controller, AppStrip):
        streams = tuple(sorted(controller.streams))
        if (filters := controller.filters) is not None and controller.loudness is not None:
            loudness, profile = filters.is_on(controller.loudness), filters.profile(controller.loudness)
    custom = _custom(controller) if isinstance(controller, CustomStrip) else {}
    return ChannelView(
        name,
        choices,
        available,
        choice,
        isinstance(controller, ChoiceStrip) and controller.choosing,
        kind,
        label,
        color,
        volume,
        muted,
        devices,
        streams,
        loudness,
        profile,
        controller.identity.name,
        choice_devices,
        choice_patterns,
        **custom,
        max_volume=top,
        min_volume=bottom,
        long_label=long_label,
        channel_long_label=controller.look.long_label or "",
        choice_long_labels=choice_long_labels,
        choice_ports=choice_ports,
        boost=boost(controller.direction, controller.device.name)
        if isinstance(controller, DeviceStrip) and controller.device is not None
        else None,
    )


def _custom(strip: CustomStrip) -> dict[str, Any]:
    """What a custom channel tells: its value, the level of its meter, and the buttons whose press does something."""
    bound = strip.value()
    return {
        "value": bound.value if bound is not None else None,
        "value_min": bound.low if bound is not None else 0.0,
        "value_max": bound.high if bound is not None else 1.0,
        "value_text": bound.text() if bound is not None else "",
        "value_format": bound.binding.format if bound is not None else "",
        "description": strip.config.description or "",
        "level": strip.level(),
        "buttons": tuple(
            # the tip says what it does; its name is apart
            ButtonView(name, button_text(replace(setup, label=None)) or "", _LEDS[led], setup.label or "")
            for name, (setup, led) in strip.pressable().items()
        ),
    }


_LEDS = {Led.OFF: "off", Led.ON: "on", Led.FLASH: "flash"}


def _color_name(color: Color) -> str:
    return "off" if color == Color.BLACK else color.name.lower()
