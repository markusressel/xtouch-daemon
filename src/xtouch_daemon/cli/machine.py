"""
A configuration against the machine it runs on (`check-config --live`): the outputs, inputs, cards and profiles it
names that aren't there, and the sound devices and applications that no channel takes yet.
"""

import difflib
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from xtouch_daemon.audio.model import AudioState, Card, Device, Direction
from xtouch_daemon.cli.sound import strip_for
from xtouch_daemon.config import presets
from xtouch_daemon.config.audio_strips import DeviceStripConfig
from xtouch_daemon.config.model import Config
from xtouch_daemon.slots.model import DEVICES

FindingKind = Literal["no_device", "no_card", "no_profile", "no_port", "device_without_channel", "app_without_channel"]


@dataclass(frozen=True)
class Finding:
    """One thing the file and the machine disagree on, or something a channel could take."""

    kind: FindingKind
    """
    `no_device`, `no_card`, `no_profile`, `no_port`: the file names one that isn't there now. `device_without_channel`
    and `app_without_channel`: an output, input or application that no channel names.
    """
    message: str
    channel: str | None = None
    """The channel the finding is about; None for a device or application without one."""


def findings(config: Config, state: AudioState) -> list[Finding]:
    """
    What `check-config --live` tells: the names of `config` that match nothing in `state`, then the outputs and
    inputs no channel names, then the applications that play and have no channel of their own.
    """
    result: list[Finding] = []
    named: set[str] = set()
    for name, strip in config.slots.channels.items():
        if isinstance(strip, DeviceStripConfig):
            result.extend(_device_findings(name, strip, state, named))
    pooled = any(candidate.show == DEVICES for stack in config.slots.scene.stacks.values() for candidate in stack)
    follows_default = {
        strip.type: name
        for name, strip in config.slots.channels.items()
        if isinstance(strip, DeviceStripConfig) and not strip.device and not strip.choices
    }
    for direction in (Direction.OUTPUT, Direction.INPUT):
        follower = follows_default.get(direction.value)
        for device in state.devices(direction):
            if device.name in named or (follower is not None and state.is_default(device)):
                # the default: the channel that follows the default controls it
                continue
            where = (
                "the pool devices takes it"
                if pooled
                else f"channel {follower} shows it while it is the default"
                if follower is not None
                else "no slot shows it"
            )
            result.append(
                Finding(
                    "device_without_channel",
                    f"{direction.value} {device.name} ({device.description}) has no channel of its own; {where}",
                )
            )
    seen: set[str] = set()
    for stream in state.streams:
        where = strip_for(stream.matches, config)
        if stream.app in seen or where.startswith("channel ") or where == "ignored":
            continue
        seen.add(stream.app)
        groups = presets.matching_stream(stream.app, stream.binary)
        preset = f" (part of {', '.join(groups)})" if groups else ""
        message = f"{stream.app}{preset} plays and has no channel; goes to {where}"
        result.append(Finding("app_without_channel", message))
    return result


def _device_findings(name: str, strip: DeviceStripConfig, state: AudioState, named: set[str]) -> list[Finding]:
    """The `device`, `choices` and `profiles` of a channel that match nothing; `named` collects what they match."""
    direction = Direction(strip.type)
    devices = state.devices(direction)
    result: list[Finding] = []
    matched: list[Device] = []
    for pattern in strip.device:
        found = [device for device in devices if device.matches(pattern)]
        matched.extend(found)
        if not found:
            result.append(Finding("no_device", _no_device(name, pattern, direction, devices), name))
    for choice in strip.choices:
        found = [device for device in devices if device.matches(choice.device)]
        matched.extend(found)
        where = f"{name}: choice {choice.title!r}"
        if choice.card is not None and choice.profile is not None:
            card_findings = _profile_findings(name, where, choice.card, choice.profile, state.cards)
            result.extend(card_findings)
            if card_findings or not _in_profile(state.cards, choice.card, choice.profile):
                # the device comes with the profile: Select switches the card to it first
                continue
        if not found:
            result.append(Finding("no_device", _no_device(where, choice.device, direction, devices), name))
        elif choice.port is not None and all(device.port_matching(choice.port) is None for device in found):
            result.append(Finding("no_port", _no_port(where, found, choice.port), name))
    cards = {device.card for device in matched if device.card}
    for profile in strip.profiles:
        for card in (card for card in state.cards if card.name in cards):
            if card.profile_named(profile.profile) is None:
                result.append(
                    Finding(
                        "no_profile", _no_profile(f"{name}: profile {profile.label!r}", card, profile.profile), name
                    )
                )
    named.update(device.name for device in matched)
    return result


def _profile_findings(channel: str, where: str, card_name: str, profile: str, cards: Iterable[Card]) -> list[Finding]:
    found = [card for card in cards if card.matches(card_name)]
    if not found:
        hint = _close(card_name, [card.name for card in cards] + [card.description for card in cards])
        return [Finding("no_card", f"{where}: card {card_name} matches no sound card now{hint}", channel)]
    return [
        Finding("no_profile", _no_profile(where, card, profile), channel)
        for card in found
        if card.profile_named(profile) is None
    ]


def _in_profile(cards: Iterable[Card], card_name: str, profile: str) -> bool:
    """Whether a card of `card_name` runs `profile` now."""
    return any(
        card.matches(card_name) and (named := card.profile_named(profile)) is not None and named.name == card.profile
        for card in cards
    )


def _no_device(where: str, pattern: str, direction: Direction, devices: Iterable[Device]) -> str:
    names = [name for device in devices for name in (device.name, device.description)]
    hint = _close(pattern, names) or " (not connected now?)"
    return f"{where}: device {pattern} matches no {direction.value} now{hint}"


def _no_profile(where: str, card: Card, profile: str) -> str:
    names = [name for each in card.profiles for name in (each.name, each.description)]
    return f"{where}: {card.name} has no profile {profile}{_close(profile, names)}"


def _no_port(where: str, devices: Iterable[Device], port: str) -> str:
    names = [name for device in devices for each in device.ports for name in (each.name, each.description)]
    return f"{where}: {', '.join(device.name for device in devices)} has no port {port}{_close(port, names)}"


def _close(name: str, names: Iterable[str]) -> str:
    """` (did you mean x?)` for the most alike of `names`, else nothing."""
    found = difflib.get_close_matches(name, [each for each in names if each], n=1, cutoff=0.6)
    return f" (did you mean {found[0]}?)" if found else ""
