"""A strip for an output or an input device, or for the default one."""

import asyncio
import logging
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from haad_mqtt_autodiscovery.entity import MQTTEntity
from haad_mqtt_autodiscovery.entity.select import MQTTSelect

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.meter import CaptureTarget
from xtouch_daemon.audio.model import AudioState, Card, Device, Direction
from xtouch_daemon.config.audio_strips import ChoiceConfig, ProfileConfig
from xtouch_daemon.config.buttons import CHOOSE, choice_names
from xtouch_daemon.config.values import EncoderMode
from xtouch_daemon.hardware.protocol import LCD_CELL_WIDTH
from xtouch_daemon.hardware.strip import Strip
from xtouch_daemon.strips.base import Identity, Level, Look, StripEnv, VolumeStrip

if TYPE_CHECKING:
    from xtouch_daemon.strips.homeassistant import HomeAssistantControls

_LOGGER = logging.getLogger(__name__)

SWITCH_TIMEOUT = 3.0
"""Seconds a switch waits for the sound server to report the new default output, before the strip follows it again."""


@dataclass(frozen=True)
class _Switch:
    """A switch of the sound card to a profile, until the card is in it."""

    card: str
    profile: str
    """The name of the profile."""
    config: ProfileConfig
    make_default: bool
    """Whether the device of the profile becomes the default (the old one was)."""


class DeviceStrip(VolumeStrip):
    """
    The volume of a device (`devices` holds its node name or description), or of the default device without
    `devices`, which follows when the default changes. A device that is not there (e.g. headphones that are switched
    off) shows "off" on a dark LCD. Its buttons do what their actions say (by default Select `default`, Rec
    `profile`):

    - `default` makes the device the default. With several devices (or wildcards, e.g. every pair of Bluetooth
      headphones) the strip shows one of those that are there: the default one, or else the one it showed last (or
      the first); on the default one, `default` switches to the next one and makes that the default.
    - `next` shows (and controls) the next of them, the default stays; until the default changes.
    - `profile` switches the sound card of the device to the next of `profiles` (e.g. from analog to digital output);
      its LED is on for every profile but the first. The label of the profile is the label of the
    strip (e.g. "Phones" for the analog output, "Speaker" for the digital one), from the press on. The devices of the
    card change with it: if the old one was the default, the new one becomes the default. A profile may have a volume
    range of its own (e.g. up to 200 % for weak speakers).
    """

    def __init__(  # noqa: PLR0913  # takes its collaborators
        self,
        strip: Strip,
        env: StripEnv,
        identity: Identity,
        direction: Direction,
        devices: tuple[str, ...],
        look: Look,
        profiles: tuple[ProfileConfig, ...] = (),
        min_volume: int | None = None,
        max_volume: int | None = None,
        encoder: EncoderMode = "volume",
        controls: HomeAssistantControls | None = None,
    ):
        super().__init__(strip, env, identity, look, min_volume, max_volume, encoder, controls)
        self.label = look.label or ("Output" if direction == Direction.OUTPUT else "Input")
        self.direction = direction
        self.devices = devices
        self.device: Device | None = None
        self.candidates: tuple[Device, ...] = ()
        """The devices of `devices` that are there."""
        self._label_option = look.label
        self.default = False
        """Whether the device shown is the default one."""
        self.profiles = profiles
        self.pinned: str | None = None
        """The device `next` went to (by name), shown instead of the default one; None: the default one."""
        self.card: Card | None = None
        """The sound card of the device shown."""
        self._switch: _Switch | None = None
        self._default_to: str | None = None
        """The device a press of `default` made the default, until the sound server reports it."""

    def _shown(self, state: AudioState) -> Device | None:
        if not self.devices:
            return state.device(self.direction, None)
        candidates = state.devices_matching(self.direction, self.devices)
        pinned = next((device for device in candidates if device.name == self.pinned), None)
        if pinned is not None and not state.is_default(pinned):
            return pinned
        self.pinned = None
        default = next((device for device in candidates if state.is_default(device)), None)
        last = next((device for device in candidates if self.device and device.name == self.device.name), None)
        return default or last or next(iter(candidates), None)

    def current(self, state: AudioState) -> tuple[Level | None, bool]:
        self.device = self._shown(state)
        self.candidates = state.devices_matching(self.direction, self.devices)
        self.card = state.card(self.device.card) if self.device is not None else None
        self._update_label()
        if self.device is None:
            return None, False
        return Level(self.device.volume, self.device.muted, self.device.balance), True

    def update(self, state: AudioState) -> None:
        super().update(state)
        self.default = self.is_default(state)
        if self._default_to is not None and state.default_name(self.direction) == self._default_to:
            self._default_to = None
        switch = self._switch
        # the device of the profile switched to is there
        if self.card is not None and self.device is not None and switch is not None:
            if (self.card.name, self.card.profile) != (switch.card, switch.profile):
                return
            self._switch = None
            if switch.make_default and not self.default:
                self.run_command(self.env.backend.set_default(self.direction, self.device.name), "make default")

    def set_look(self, look: Look) -> None:
        super().set_look(look)
        self._label_option = look.label

    def _update_label(self) -> None:
        """The label of the profile, else the configured one, else the start of the description of the device."""
        if (profile := self._profile()) is not None:
            self.label = profile.label
        elif self._label_option is not None:
            self.label = self._label_option
        elif self.devices and self.device is not None:
            self.label = self.device.description[:LCD_CELL_WIDTH]

    def volume_range(self) -> tuple[int, int]:
        bottom, top = super().volume_range()
        if (profile := self._profile()) is None:
            return bottom, top
        return (
            bottom if profile.min_volume is None else profile.min_volume,
            top if profile.max_volume is None else profile.max_volume,
        )

    def long_label(self) -> str:
        # the long label of the profile whose label it shows, else of the channel
        if (profile := self._profile()) is not None:
            return profile.long_label or profile.label
        return super().long_label()

    def _profile(self) -> ProfileConfig | None:
        """The profile the card is in (or switches to), None for another one."""
        if self._switch is not None:
            return self._switch.config
        index = self.profile_index()
        return None if index is None else self.profiles[index]

    def profile_index(self) -> int | None:
        """Which of `profiles` the card of the device is in, None for another one (or without a card)."""
        if self.card is None:
            return None
        active = self.card.profile_named(self.card.profile)
        return next(
            (i for i, profile in enumerate(self.profiles) if active is not None and active.matches(profile.profile)),
            None,
        )

    def recording(self, state: AudioState) -> bool:
        return self.device is not None and state.is_recorded(self.device)

    @property
    def title(self) -> str:
        return self.label

    def playing(self, state: AudioState) -> bool:
        return self.device is not None and self.device.running

    def is_default(self, state: AudioState) -> bool:
        return self.device is not None and state.is_default(self.device)

    def meter_targets(self, state: AudioState) -> set[CaptureTarget]:
        device = self._shown(state)
        if not self.meter or device is None:
            return set()
        # a device with a boost: the sink or source of the boost, what applications play to or record from
        return {CaptureTarget(device.endpoint, monitor=self.direction == Direction.OUTPUT)}

    def is_playing(self, target: CaptureTarget, state: AudioState) -> bool:
        device = state.device(self.direction, target.node)
        return device is not None and device.running

    def target_gain(self, target: CaptureTarget, state: AudioState) -> float | None:
        device = state.device(self.direction, target.node)
        return None if device is None else device.gain

    def action_lit(self, action: str, state: AudioState) -> bool:
        match action:
            case "default":
                return self.is_default(state)
            case "next":
                return self.shows_other()
            case "profile":
                return self.profile_index() not in (None, 0)
            case _:
                return False

    def shows_other(self) -> bool:
        return self.pinned is not None

    def do(self, action: str) -> None:
        match action:
            case "default":
                self.make_default()
            case "next":
                self.show_next()
            case "profile" if self.profiles:
                self._switch_profile()
            case _:
                super().do(action)

    def make_default(self) -> None:
        """The device shown becomes the default; when it is, the next one of the devices."""
        if not self.devices or self.device is None:
            return
        target = self.device
        # a press a moment ago counts, though the sound server has not reported the new default yet
        default = self._default_to if self._default_to is not None else target.name if self.default else None
        names = [device.name for device in self.candidates]
        if default in names and len(names) > 1:
            # the next one of them
            target = self.candidates[(names.index(default) + 1) % len(names)]
        self.pinned = None
        self._default_to = target.name
        self.run_command(self._set_default(target.name), "make default")

    async def _set_default(self, name: str) -> None:
        try:
            await self.env.backend.set_default(self.direction, name)
        except AudioCommandError:
            if self._default_to == name:
                self._default_to = None
            raise

    def show_next(self) -> None:
        """The strip shows the next of the devices that are there; the default stays (see `pinned`)."""
        if self.device is None or len(self.candidates) < 2 or self.state_known is None:
            return
        target = self.candidates[(self.candidates.index(self.device) + 1) % len(self.candidates)]
        self.pinned = target.name
        self.update(self.state_known)

    def _switch_profile(self) -> None:
        card = self.card
        if card is None:
            return
        index = self.profile_index()
        wanted = self.profiles[0 if index is None else (index + 1) % len(self.profiles)]
        profile = card.profile_named(wanted.profile)
        if profile is None:
            _LOGGER.warning(f"{self.identity.name}: {card.name} has no profile {wanted.profile!r}")
            return
        self._switch = _Switch(card.name, profile.name, wanted, make_default=self.default)
        self.label = wanted.label
        self.show()
        self.run_command(self._set_profile(self._switch), f"switch to {wanted.label}")

    async def _set_profile(self, switch: _Switch) -> None:
        try:
            await self.env.backend.set_card_profile(switch.card, switch.profile)
        except AudioCommandError:
            if self._switch is switch:
                self._switch = None
                # back to the label of the profile the card is still in
                self._update_label()
                self.show()
            raise

    async def apply_volume(self, percent: int) -> None:
        if self.device is not None:
            await self.env.backend.set_device_volume(self.direction, self.device.name, percent)

    async def apply_mute(self, muted: bool) -> None:
        if self.device is not None:
            await self.env.backend.set_device_mute(self.direction, self.device.name, muted)

    async def apply_balance(self, balance: float) -> None:
        if self.device is not None:
            await self.env.backend.set_device_balance(self.direction, self.device.name, balance)


@dataclass(frozen=True)
class _Choosing:
    """A press of Select on a strip with choices: the choice it goes to, until its device is the default."""

    choice: int
    """Which of the choices, from 0."""
    previous: int | None
    """The choice shown before, to go back to if the switch fails."""
    card: str | None = None
    """The card that switches to `profile` first (by name), None once it is in it, or for a choice without one."""
    profile: str | None = None
    """The name of the profile."""
    defaulted: bool = False
    """Whether the device of the choice was switched to its port and made the default."""


class ChoiceStrip(DeviceStrip):
    """
    One of several devices (`choices`), each maybe in a profile of its sound card: e.g. headphones on the analog
    output and speakers on the digital one of the same card, and Bluetooth headphones. The strip shows the choice
    whose device is the default, or else the one it showed last, or else the first one there is. Select goes to the
    next choice there is (one whose device is there, or whose card has its profile): it switches the card to the
    profile first, if it is in another one, and then makes the device the default. The label shows the choice at
    once; a switch that fails goes back. A press while a switch is on its way goes on from where it goes. Until the
    device of the choice is there, the strip keeps the backlight, fader and volume it showed, and takes no input.

    A choice whose `device` is a pattern (`bluez_output.*`) and that has no `card` stands for every device it
    matches that no other choice names: each becomes a choice of its own when it is first there, where the pattern is
    in the list, named by the label of the pattern (the second "Buds 2", ...) or else by its description. It stays
    while the strip lives, not there while its device is gone.

    Choices with a `port` can share a device: the speakers and the headphone jack of one output. Such a choice is there
    while its port isn't unplugged (or is the active one all the same), and it is the default only while its port is
    the active one, so the strip follows a port that the sound server switches, e.g. when headphones are plugged in.

    With `shared_mute`, Mute belongs to the strip and not to the device: a switch mutes or unmutes the device it goes
    to before that becomes the default, and a default that something else switched gets the Mute once the strip sees
    it. A change of Mute on the default device itself (e.g. in pavucontrol) is a change of the strip's.

    With [mqtt], `select.<ns>_<id>_output` (or `_input`) in Home Assistant chooses too: one option per entry of
    `choices`, a pattern's for all of its devices.
    """

    def __init__(  # noqa: PLR0913  # takes its collaborators
        self,
        strip: Strip,
        env: StripEnv,
        identity: Identity,
        direction: Direction,
        choices: tuple[ChoiceConfig, ...],
        look: Look,
        min_volume: int | None = None,
        max_volume: int | None = None,
        encoder: EncoderMode = "volume",
        controls: HomeAssistantControls | None = None,
        shared_mute: bool = False,
    ):
        """With a bridge, the choice is an entity in Home Assistant too."""
        super().__init__(
            strip,
            env,
            identity,
            direction,
            (),
            look,
            min_volume=min_volume,
            max_volume=max_volume,
            encoder=encoder,
            controls=controls,
        )
        self.entries = choices
        """The `choices` of the configuration; a pattern among them stands for several choices (see `_expand`)."""
        self.ha_options = _options(choices)
        """The names of the entries in Home Assistant: their labels (or devices), made unique."""
        self._keys: list[tuple[int, str | None]] = [
            (entry, None) for entry, choice in enumerate(choices) if not _expands(choice)
        ]
        """Per choice its entry, and for a choice of a pattern the name of its device."""
        self.choices: tuple[ChoiceConfig, ...] = tuple(choices[entry] for entry, _ in self._keys)
        """The choices: the entries, a pattern as one choice per device it found."""
        self.options = _options(self.choices)
        """The names of the choices: their labels (or devices), made unique."""
        self.choice: int | None = None
        """The choice shown, from 0; None while none is there."""
        self.available: tuple[int, ...] = ()
        """The choices that are there."""
        self._devices: dict[int, Device] = {}
        """The device of each choice that is there."""
        self._choosing: _Choosing | None = None
        self._range: tuple[int, int] | None = None
        """The volume range of the output shown last: kept while the output of a switch is on its way."""
        self.pinned_choice: int | None = None
        """The choice `next` went to, shown instead of the default one; None: the default one."""
        self._connected: frozenset[int] | None = None
        """The choices whose device was there at the last state; None before the first state of a sound server."""
        self._back: dict[int, int] = {}
        """
        The choice to go back to when the device of a `switch_on_connect` choice leaves, by that choice; forgotten when
        another choice is chosen.
        """
        self.shared_mute = shared_mute
        """Whether Mute holds for all choices."""
        self._mute: bool | None = None
        """With `shared_mute`, the Mute of the strip; None until one of the choices was the default."""
        self._mute_on: tuple[str | None, ...] | None = None
        """What has the Mute of the strip: the device, its port (each has a Mute) and the node of its boost."""
        self._mute_sent = False
        """Whether the sound server has yet to report `_mute`: states from before it don't change `_mute`."""
        self._mute_task: asyncio.Task[None] | None = None
        """Gives a device that became the default the Mute of the strip (`_share_mute`)."""
        self._state = AudioState()
        self.recent: list[str] = []
        """
        The choices that were the default, by their `options`, the latest last: `step()` goes back to the latest of a
        subset. Kept over a reload (`carry()`), not over a restart.
        """
        self.ha_select: MQTTSelect | None = None
        if env.bridge is not None:
            self.ha_select = MQTTSelect(
                env.bridge.config.namespace,
                f"{identity.id}_{direction.value}",
                f"{identity.name} {direction.value}",
                options=list(self.ha_options),
                icon="mdi:speaker" if direction == Direction.OUTPUT else "mdi:microphone",
                device=env.bridge.device,
            )
            env.bridge.watch(self.ha_select, lambda _: self._publish_choice())
            env.bridge.watch_commands(self.ha_select, self._chosen_in_home_assistant)

    @property
    def choice_ports(self) -> tuple[str, ...]:
        """
        The name of the port of each choice on its device, empty for a choice without one or that isn't there; nothing
        while no choice has a port.
        """
        if all(choice.port is None for choice in self.choices):
            return ()
        ports = [
            device.port_matching(choice.port)
            if (device := self._devices.get(index)) is not None and choice.port is not None
            else None
            for index, choice in enumerate(self.choices)
        ]
        return tuple(port.name if port is not None else "" for port in ports)

    @property
    def choice_devices(self) -> tuple[str, ...]:
        """The node name of the device of each choice, empty for a choice whose device isn't there."""
        return tuple(self._devices[index].name if index in self._devices else "" for index in range(len(self.choices)))

    # -- which choice -----------------------------------------------------------------------------------------------

    def _device_of(self, state: AudioState, choice: ChoiceConfig) -> Device | None:
        """The device of the choice, if it has the port of the choice (plugged in or not)."""
        return next(
            (
                device
                for device in state.devices_matching(self.direction, (choice.device,))
                if choice.port is None or device.port_matching(choice.port) is not None
            ),
            None,
        )

    @staticmethod
    def _on_port(device: Device, choice: ChoiceConfig) -> bool:
        """Whether the device plays to the port of the choice now (always, without one)."""
        if choice.port is None:
            return True
        port = device.port_matching(choice.port)
        return port is not None and port.name == device.port

    @staticmethod
    def _plugged(device: Device, choice: ChoiceConfig) -> bool:
        """Whether the port of the choice may have something plugged in (some cards can't tell)."""
        if choice.port is None:
            return True
        port = device.port_matching(choice.port)
        return port is not None and port.available is not False

    def _active_there(self, state: AudioState, index: int) -> bool:
        """Whether the choice is what plays by default: its device is the default, on its port."""
        device = self._devices.get(index)
        return device is not None and state.is_default(device) and self._on_port(device, self.choices[index])

    def is_default(self, state: AudioState) -> bool:
        return self.choice is not None and self._active_there(state, self.choice)

    def _has_profile(self, state: AudioState, choice: ChoiceConfig) -> bool:
        """Whether the card of the choice is there and has its profile (its device comes with a switch)."""
        if choice.card is None or choice.profile is None:
            return False
        card = state.card_matching(choice.card)
        return card is not None and card.profile_named(choice.profile) is not None

    def _active(self, state: AudioState) -> int | None:
        if self._choosing is not None:
            return self._choosing.choice
        pinned = self._devices.get(self.pinned_choice) if self.pinned_choice is not None else None
        if (
            pinned is not None
            and self.pinned_choice is not None
            and not state.is_default(pinned)
            and self._on_port(pinned, self.choices[self.pinned_choice])
        ):
            return self.pinned_choice
        self.pinned_choice = None
        defaults = [index for index in self._devices if self._active_there(state, index)]
        if defaults:
            return self.choice if self.choice in defaults else defaults[0]
        # none of them is the default: not one whose device plays to the port of another choice
        there = [
            index
            for index in self.available
            if index not in self._devices or self._on_port(self._devices[index], self.choices[index])
        ] or list(self.available)
        return self.choice if self.choice in there else next(iter(there), None)

    def _expand(self, state: AudioState) -> None:
        """
        The devices of the patterns that are there for the first time become choices, after the others of their
        pattern; a device that a choice without a pattern (or an earlier pattern) has is left out.
        """
        claimed = {
            device.name
            for entry in self.entries
            if not _expands(entry)
            for device in state.devices_matching(self.direction, (entry.device,))
            if entry.port is None or device.port_matching(entry.port) is not None
        }
        claimed |= {device for _, device in self._keys if device is not None}
        keys = list(self._keys)
        added: dict[tuple[int, str | None], ChoiceConfig] = {}
        for index, entry in enumerate(self.entries):
            if not _expands(entry):
                continue
            for device in state.devices_matching(self.direction, (entry.device,)):
                if device.name in claimed:
                    continue
                claimed.add(device.name)
                count = sum(1 for key in keys if key[0] == index)
                label = device.description if entry.label is None else entry.label
                if entry.label is not None and count:
                    label = f"{entry.label} {count + 1}"
                key = (index, device.name)
                keys.insert(sum(1 for each in keys if each[0] <= index), key)
                added[key] = entry.model_copy(update={"label": label, "device": device.name})
        if not added:
            return
        old = dict(zip(self._keys, self.choices, strict=True))
        moved = {before: keys.index(key) for before, key in enumerate(self._keys)}
        self._keys = keys
        self.choices = tuple(old.get(key) or added[key] for key in keys)
        self.options = _options(self.choices)
        self._renumber(moved)

    def _renumber(self, moved: dict[int, int]) -> None:
        """The choices kept by the strip at their new places, after choices were added before them."""

        def at(index: int | None) -> int | None:
            return None if index is None else moved[index]

        self.choice = at(self.choice)
        self.pinned_choice = at(self.pinned_choice)
        if self._choosing is not None:
            self._choosing = replace(
                self._choosing, choice=moved[self._choosing.choice], previous=at(self._choosing.previous)
            )
        self._back = {moved[index]: moved[back] for index, back in self._back.items()}
        if self._connected is not None:
            self._connected = frozenset(moved[index] for index in self._connected)

    def members(self, name: str) -> tuple[int, ...] | None:
        """
        The choices of a name: the choices of a pattern by the name of its entry (`ha_options`, e.g. "Buds"), else
        one by its name (`options`, also ignoring case) or `#N` (from 1). None: no such name.
        """
        folded = name.casefold()
        for entry, choice in enumerate(self.entries):
            if _expands(choice) and self.ha_options[entry].casefold() == folded:
                return tuple(index for index, key in enumerate(self._keys) if key[0] == entry)
        if name in self.options:
            return (self.options.index(name),)
        matches = [index for index, option in enumerate(self.options) if option.casefold() == folded]
        if len(matches) == 1:
            return (matches[0],)
        if name.startswith("#") and name[1:].isdigit() and 1 <= int(name[1:]) <= len(self.options):
            return (int(name[1:]) - 1,)
        return None

    def named(self, names: tuple[str, ...]) -> tuple[int, ...]:
        """
        The choices of the names of `choose:` or `choice:` (see `members`), in the order of the file; a name the file
        checked but `members` doesn't know (a choice without a label is named by its `device`) by its entry.
        """
        found: set[int] = set()
        for name in names:
            members = self.members(name)
            if members is None:
                entries = {
                    entry for entry, choice in enumerate(self.entries) if choice.title.casefold() == name.casefold()
                }
                members = tuple(index for index, key in enumerate(self._keys) if key[0] in entries)
            found.update(members)
        return tuple(sorted(found))

    def _shown_choice(self) -> int | None:
        """The choice the strip shows, or the one a switch goes to."""
        return self._choosing.choice if self._choosing is not None else self.choice

    def choose_among(self, names: tuple[str, ...]) -> None:
        """
        `choose:`: one name switches to it (a pattern's to the one of its devices chosen last), several step through
        them, as `channel ... choose --toggle` does.
        """
        indexes = self.named(names)
        target = self.latest(indexes) if len(names) == 1 else self.step(1, frozenset(indexes))
        if target is None:
            _LOGGER.info(f"{self.identity.name}: none of {', '.join(names)} is there")
        elif not self.chosen(target):
            self.choose(target)

    def action_lit(self, action: str, state: AudioState) -> bool:
        if action.startswith(CHOOSE):
            # like `profile`: lit for each of the choices but the first; with one, while it shows that one
            names = choice_names(action)
            shown = self._shown_choice()
            return shown in self.named(names) and (len(names) == 1 or shown not in self.named(names[:1]))
        return super().action_lit(action, state)

    def choice_lit(self, names: tuple[str, ...]) -> bool:
        return self._shown_choice() in self.named(names)

    def do(self, action: str) -> None:
        if action.startswith(CHOOSE):
            self.choose_among(choice_names(action))
        else:
            super().do(action)

    def latest(self, indexes: tuple[int, ...]) -> int | None:
        """Of the choices that are there, the one that was the default last (see `recent`), else the first."""
        there = [index for index in indexes if index in self.available]
        for option in reversed(self.recent):
            if option in self.options and self.options.index(option) in there:
                return self.options.index(option)
        return there[0] if there else None

    def current(self, state: AudioState) -> tuple[Level | None, bool]:
        self._state = state
        self._expand(state)
        self._devices = {}
        for index, choice in enumerate(self.choices):
            device = self._device_of(state, choice)
            if device is not None and (self._plugged(device, choice) or self._on_port(device, choice)):
                self._devices[index] = device
        self.available = tuple(
            index
            for index, choice in enumerate(self.choices)
            if index in self._devices or self._has_profile(state, choice)
        )
        self._follow_switch(state)
        shown = self.choice
        self.choice = self._active(state)
        self._follow_connections(state, shown)
        self.device = self._devices.get(self.choice) if self.choice is not None else None
        self.candidates = tuple(self._devices.values())
        self.card = None
        self._remember(state)
        self._follow_mute(state)
        self._update_label()
        self._publish_choice()
        if self.device is None:
            if self._choosing is not None and self.level is not None:
                # the output of the choice is on its way (its card switches profile): the strip stays as it was,
                # instead of going dark for that moment
                return self.level, True
            return None, False
        muted = self.device.muted
        if self._mute is not None and (self._choosing is not None or self._mute_task is not None):
            # the device gets the Mute of the strip in a moment: the LED doesn't blink meanwhile
            muted = self._mute
        return Level(self.device.volume, muted, self.device.balance), True

    def accepts_input(self) -> bool:
        """Not while the output of a switch is on its way: there is nothing to set yet."""
        return super().accepts_input() and self.device is not None

    def _follow_switch(self, state: AudioState) -> None:
        """Carries a switch on: the profile first, then the default, until the device is the default."""
        choosing = self._choosing
        if choosing is None:
            return
        if choosing.card is not None:
            card = state.card(choosing.card)
            if card is None:
                _LOGGER.warning(f"{self.identity.name}: {choosing.card} went away during the switch")
                self._choosing = None
                return
            if card.profile != choosing.profile:
                return
            choosing = self._choosing = replace(choosing, card=None, profile=None)
        # also with its port unplugged, which shows only once the card is in the profile
        choice = self.choices[choosing.choice]
        device = self._device_of(state, choice)
        if device is None:
            # the device of the profile is not there yet
            return
        if state.is_default(device) and self._on_port(device, choice):
            self._choosing = None
        elif not choosing.defaulted:
            self._choosing = replace(choosing, defaulted=True)
            self.run_command(self._make_default(self._choosing, device), "make default")

    def _follow_connections(self, state: AudioState, shown: int | None) -> None:
        """
        Switches to a `switch_on_connect` choice whose device connected (or whose port got a plug), and back to the
        choice before when it leaves while it is shown. Not at the first state of a sound server: what is there then was
        there before.
        """
        if not state.connected:
            self._connected = None
            return
        there = frozenset(
            index for index, device in self._devices.items() if self._plugged(device, self.choices[index])
        )
        before, self._connected = self._connected, there
        if before is None or self._choosing is not None:
            return
        for index in sorted(there - before):
            if self.choices[index].switch_on_connect and index != shown:
                _LOGGER.info(f"{self.identity.name}: {self.choices[index].title} connected")
                if shown is not None:
                    self._back[index] = shown
                self.run_command(self._choose_soon(index), f"switch to {self.choices[index].title}")
                return
        for index in sorted(before - there):
            back = self._back.pop(index, None)
            if back is not None and back in self.available:
                _LOGGER.info(
                    f"{self.identity.name}: {self.choices[index].title} left, back to {self.choices[back].title}"
                )
                self.run_command(self._choose_soon(back), f"switch to {self.choices[back].title}")
                return

    async def _choose_soon(self, index: int) -> None:
        """`choose()`, after the state that called for it is shown."""
        if index in self.available:
            back = dict(self._back)
            self.choose(index)
            self._back = back

    def _remember(self, state: AudioState) -> None:
        """The choice whose device is the default goes last in `recent`."""
        if self._choosing is not None or self.choice is None or self.device is None:
            return
        if not self.is_default(state):
            return
        option = self.options[self.choice]
        if self.recent[-1:] != [option]:
            if option in self.recent:
                self.recent.remove(option)
            self.recent.append(option)

    def carry(self, before: ChoiceStrip) -> None:
        """
        From the strip of the same channel before a reload: the order the choices were the default in, and the Mute of
        the strip.
        """
        self.recent = list(before.recent)
        if self.shared_mute:
            self._mute = before._mute

    # -- the Mute of all choices (`shared_mute`) --------------------------------------------------------------------

    def _follow_mute(self, state: AudioState) -> None:
        """
        Another device (or port) as the default gets the Mute of the strip, unless a switch of the strip gave it
        already; the one that has it changes the Mute of the strip.
        """
        device = self.device
        if self._choosing is not None:
            # whichever device is the default in the end, also the one before after a switch that fails
            self._mute_on = None
            return
        if not self.shared_mute or device is None or not self.is_default(state):
            return
        on = (device.name, device.port, device.boost_node)
        moved, self._mute_on = on != self._mute_on, on
        if self._mute is None or device.muted == self._mute:
            self._mute = device.muted
            self._mute_sent = False
            self._end_mute_task()
        elif moved:
            _LOGGER.info(f"{self.identity.name}: {device.name} {'muted' if self._mute else 'unmuted'} as the strip")
            self._mute_sent = True
            self._end_mute_task()
            self._mute_task = self._tasks.spawn(
                self._share_mute(device.name, self._mute), f"{self.identity.name}: shared mute"
            )
        elif not self._mute_sent:
            self._mute = device.muted

    async def _share_mute(self, name: str, muted: bool) -> None:
        """The Mute of the strip to a device that is the default; if it doesn't, the strip takes the device's."""
        try:
            await self.env.backend.set_device_mute(self.direction, name, muted)
            await asyncio.sleep(SWITCH_TIMEOUT)
            _LOGGER.warning(f"{self.identity.name}: {name} did not take the mute in {SWITCH_TIMEOUT:g} s")
        except AudioCommandError as e:
            _LOGGER.warning(f"{self.identity.name}: shared mute: {e}")
        self._mute_task = None
        self._mute_sent = False
        self.update(self._state)

    def _end_mute_task(self) -> None:
        if self._mute_task is not None:
            self._mute_task.cancel()
            self._mute_task = None

    async def apply_mute(self, muted: bool) -> None:
        # a device that `next` only shows has a Mute of its own
        if not self.shared_mute or not (self._choosing is not None or self.is_default(self._state)):
            await super().apply_mute(muted)
            return
        before, self._mute = self._mute, muted
        self._mute_sent = True
        self._end_mute_task()
        try:
            await super().apply_mute(muted)
        except AudioCommandError:
            self._mute = before
            self._mute_sent = False
            raise

    def _choice_config(self) -> ChoiceConfig | None:
        return self.choices[self.choice] if self.choice is not None else None

    def long_label(self) -> str:
        # a choice with a label of its own has its own name; one without shows the label of the channel
        choice = self._choice_config()
        if choice is not None and choice.long_label is not None:
            return choice.long_label
        if choice is not None and choice.label is not None:
            return choice.label
        # as `_update_label()`: no profiles here
        return self.look.long_label or self.label

    def _update_label(self) -> None:
        """The label of the choice, else the configured one, else the start of the description of its device."""
        choice = self._choice_config()
        if choice is not None and choice.label is not None:
            self.label = choice.label
        elif self._label_option is not None:
            self.label = self._label_option
        elif self.device is not None:
            self.label = self.device.description[:LCD_CELL_WIDTH]
        elif choice is not None:
            self.label = choice.device[:LCD_CELL_WIDTH]

    def volume_range(self) -> tuple[int, int]:
        if self.device is None and self._choosing is not None and self._range is not None:
            # the strip still shows the volume of the output before: on its range, or the fader jumps
            return self._range
        bottom, top = VolumeStrip.volume_range(self)
        choice = self._choice_config()
        if choice is not None:
            bottom = bottom if choice.min_volume is None else choice.min_volume
            top = top if choice.max_volume is None else choice.max_volume
        self._range = (bottom, top)
        return bottom, top

    def meter_targets(self, state: AudioState) -> set[CaptureTarget]:
        if not self.meter or self.device is None:
            return set()
        return {CaptureTarget(self.device.endpoint, monitor=self.direction == Direction.OUTPUT)}

    # -- switching --------------------------------------------------------------------------------------------------

    def shows_other(self) -> bool:
        return self.pinned_choice is not None

    def make_default(self) -> None:
        """The choice shown becomes the default; when it is, the next choice there is (see `choose`)."""
        if not self.available:
            return
        self.pinned_choice = None
        if self._choosing is None and self.choice in self._devices and not self.default:
            # the one shown, which is not the default: it becomes the default
            self.choose(self.choice)
            return
        base = self._choosing.choice if self._choosing is not None else self.choice
        after = [index for index in self.available if base is None or index > base]
        self.choose((after or list(self.available))[0])

    def step(self, step: int, only: frozenset[int] | None = None) -> int | None:
        """
        The choice after (`step` 1) or before (-1) the one shown, of those there are, wrapping around, in the order of
        the file; with `only`, of those of the subset. From a choice outside the subset, the one of the subset that
        was the default last (see `recent`), else its first. None: none of them is there.
        """
        there = [index for index in self.available if only is None or index in only]
        if not there:
            return None
        base = self._choosing.choice if self._choosing is not None else self.choice
        if only is not None and base not in only:
            return self.latest(tuple(there))
        if base is None:
            return there[0] if step > 0 else there[-1]
        if step > 0:
            return next((index for index in there if index > base), there[0])
        return next((index for index in reversed(there) if index < base), there[-1])

    @property
    def choosing(self) -> bool:
        """Whether a switch is on its way (the card switches profile, or the device becomes the default)."""
        return self._choosing is not None

    def chosen(self, index: int) -> bool:
        """Whether the choice is the default already, with no switch on its way."""
        return self._choosing is None and self.choice == index and self.is_default(self._state)

    def show_next(self) -> None:
        """
        The strip shows the next choice whose device is there; the default stays (see `pinned_choice`). Not another port
        of a device: its volume is that of the port that plays.
        """
        there = sorted(i for i, device in self._devices.items() if self._on_port(device, self.choices[i]))
        if self.choice is None or len(there) < 2 or self._choosing is not None:
            return
        after = [index for index in there if index > self.choice]
        self.pinned_choice = (after or there)[0]
        self.update(self._state)

    def choose(self, index: int) -> None:
        """Switches to the choice: its profile first, if its card is in another one, then its port and the default."""
        self.pinned_choice = None
        # chosen: no way back from a choice that connected
        self._back.clear()
        state = self._state
        choice = self.choices[index]
        device = self._devices.get(index)
        card = state.card_matching(choice.card) if choice.card is not None else None
        profile = card.profile_named(choice.profile) if card is not None and choice.profile is not None else None
        # the profile the card is going to, during a switch the state doesn't show yet
        going = (
            self._choosing.profile
            if self._choosing is not None and card is not None and self._choosing.card == card.name
            else None
        )
        if card is not None and profile is not None and (going or card.profile) != profile.name:
            choosing = _Choosing(index, self.choice, card.name, profile.name)
            self._choosing = choosing
            self.run_command(self._set_choice_profile(choosing, card.name, profile.name), f"switch to {choice.title}")
        elif device is not None:
            choosing = _Choosing(index, self.choice, defaulted=True)
            self._choosing = choosing
            self.run_command(self._make_default(choosing, device), "make default")
        else:
            _LOGGER.warning(f"{self.identity.name}: {choice.title} is not there")
            return
        _LOGGER.info(f"{self.identity.name}: switching to {choice.title}")
        # the label of the choice at once, the sound server follows
        self.update(state)

    async def _set_choice_profile(self, choosing: _Choosing, card: str, profile: str) -> None:
        try:
            await self.env.backend.set_card_profile(card, profile, self._mute)
        except AudioCommandError:
            self._failed(choosing)
            raise

    async def _make_default(self, choosing: _Choosing, device: Device) -> None:
        choice = self.choices[choosing.choice]
        port = device.port_matching(choice.port) if choice.port is not None else None
        try:
            if port is not None and port.name != device.port:
                # before the default: the sound comes from the right place at once
                await self.env.backend.set_device_port(self.direction, device.name, port.name)
            if self._mute is not None:
                # after the port, which has a Mute of its own
                await self.env.backend.set_device_mute(self.direction, device.name, self._mute)
            await self.env.backend.set_default(self.direction, device.name)
        except AudioCommandError:
            self._failed(choosing)
            raise
        # the sound server reports it with a later state, and the states before still have the old default: the
        # choice stays until `_follow_switch` sees the device as the default, or the time is up
        await asyncio.sleep(SWITCH_TIMEOUT)
        if self._choosing is choosing:
            on_port = f" on the port {port.name}" if port is not None else ""
            _LOGGER.warning(
                f"{self.identity.name}: {device.name} did not become the default{on_port} in {SWITCH_TIMEOUT:g} s"
            )
            self._choosing = None
            self.update(self._state)

    def _failed(self, choosing: _Choosing) -> None:
        """Back to what the sound server says, unless another press came in the meantime."""
        if self._choosing is choosing:
            self._choosing = None
            self.choice = choosing.previous
            self.update(self._state)

    # -- Home Assistant ---------------------------------------------------------------------------------------------

    @property
    def entities(self) -> dict[MQTTEntity, str | None]:
        entities = super().entities
        if self.ha_select is not None:
            entities[self.ha_select] = self._ha_option() or self.ha_options[0]
        return entities

    def _ha_option(self) -> str | None:
        """The option of the entry of the choice shown."""
        return None if self.choice is None else self.ha_options[self._keys[self.choice][0]]

    def _chosen_in_home_assistant(self, option: str) -> None:
        if option not in self.ha_options:
            return
        entry = self.ha_options.index(option)
        index = self.latest(tuple(index for index, key in enumerate(self._keys) if key[0] == entry))
        if index is None:
            _LOGGER.warning(f"{self.identity.name}: {option} is not there")
            self._publish_choice()
        elif index == self.choice and self._choosing is None:
            # already there; the state goes back to it
            self._publish_choice()
        else:
            self.choose(index)

    def _publish_choice(self) -> None:
        """Home Assistant shows the choice of the strip: a state that says otherwise is put right."""
        select = self.ha_select
        bridge = self.env.bridge
        if (
            select is None
            or bridge is None
            or not bridge.ready
            or self.choice is None
            or self.pinned_choice is not None
        ):
            # (a choice `next` shows is not the one chosen)
            return
        option = self.ha_options[self._keys[self.choice][0]]
        if select.target_state != option:
            self.run_command(select.set_state(option), "mqtt choice")

    def close(self) -> None:
        super().close()
        if self.ha_select is not None and self.env.bridge is not None:
            self.env.bridge.unwatch(self.ha_select)


def _expands(choice: ChoiceConfig) -> bool:
    """
    Whether the choice stands for every device of a pattern (see `ChoiceStrip`): one with a card switches first, and one
    with a port names a place of one device.
    """
    return choice.card is None and choice.port is None and ("*" in choice.device or "?" in choice.device)


def _options(choices: tuple[ChoiceConfig, ...]) -> tuple[str, ...]:
    """The titles of the choices, the second and later of the same title with a number: options must differ."""
    options: list[str] = []
    for choice in choices:
        option, number = choice.title, 1
        while option in options:
            number += 1
            option = f"{choice.title} {number}"
        options.append(option)
    return tuple(options)
