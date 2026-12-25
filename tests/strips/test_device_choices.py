"""
Device strips with choices: Select steps through them, with the profile they need.
"""

import asyncio
import dataclasses

import pytest

from tests.support.audio import FakeBackend, output
from tests.support.hardware import RecordingSurface
from tests.support.strips import ID
from tests.support.tasks import settle
from xtouch_daemon.audio.meter import CaptureTarget
from xtouch_daemon.audio.model import AudioState, Card, Direction, Port, Profile
from xtouch_daemon.config.audio_strips import ChoiceConfig
from xtouch_daemon.config.buttons import ButtonSetup
from xtouch_daemon.hardware.protocol import Button, Color, Led
from xtouch_daemon.strips.base import Look, StripEnv
from xtouch_daemon.strips.device import SWITCH_TIMEOUT, ChoiceStrip

CARD = "alsa_card.pci-0000_11_00.4"


PHONES_PROFILE = Profile("output:analog-stereo+input:analog-stereo", "Analog Stereo Output + Analog Stereo Input")


SPEAKER_PROFILE = Profile("output:iec958-stereo+input:analog-stereo", "Digital Stereo (IEC958) Output + Analog Input")


PHONES = "alsa_output.pci-0000_11_00.4.analog-stereo"


SPEAKER = "alsa_output.pci-0000_11_00.4.iec958-stereo"


BUDS = "bluez_output.AA_BB.1"


CHOICES = (
    ChoiceConfig(label="Phones", device=PHONES, card=CARD, profile=PHONES_PROFILE.name),
    # by the description of the card and of the profile
    ChoiceConfig(
        label="Speaker", device=SPEAKER, card="Family 17h*", profile=SPEAKER_PROFILE.description, max_volume=200
    ),
    ChoiceConfig(label="Buds", device="bluez_output.*"),
)


def sound(
    profile: Profile = PHONES_PROFILE, default: str | None = PHONES, buds: bool = True, volume: int = 50
) -> AudioState:
    """The onboard card in `profile` (its output is the one of the profile), and maybe Bluetooth headphones."""
    device = PHONES if profile == PHONES_PROFILE else SPEAKER
    return AudioState(
        outputs=(output(device, volume, card=CARD), *((output(BUDS, 30),) if buds else ())),
        cards=(Card(CARD, profile.name, (PHONES_PROFILE, SPEAKER_PROFILE), "Family 17h/19h HD Audio Controller"),),
        default_output=default,
    )


def make_choices(
    surface: RecordingSurface,
    env: StripEnv,
    choices: tuple[ChoiceConfig, ...] = CHOICES,
    label: str | None = None,
    shared_mute: bool = False,
) -> ChoiceStrip:
    # Select as the configuration has it: it makes the choice the default
    look = Look(label, "cyan", buttons={Button.SELECT: ButtonSetup("default", led="press")})
    return ChoiceStrip(surface.strips[0], env, ID, Direction.OUTPUT, choices, look, shared_mute=shared_mute)


async def test_the_choice_of_the_default_shows_with_its_label_and_range(
    surface: RecordingSurface, env: StripEnv
) -> None:
    strip = make_choices(surface, env)
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, volume=150))

    s = surface.strips[0]
    assert s.text == ["Speaker", "150%"]
    assert strip.volume_range() == (0, 200)
    assert s.leds[Button.SELECT] == Led.ON
    assert strip.available == (0, 1, 2)
    assert strip.meter_targets(sound(SPEAKER_PROFILE, default=SPEAKER)) == {CaptureTarget(SPEAKER, monitor=True)}

    strip.update(sound(default=BUDS))
    assert s.text == ["Buds", "30%"]
    # the range of the strip
    assert strip.volume_range() == (0, 100)


async def test_select_cycles_through_the_choices_with_the_profile_first(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env)
    s = surface.strips[0]
    strip.update(sound())
    assert s.text[0] == "Phones"

    strip.on_button(Button.SELECT, True)
    await settle()
    # the card first, the label at once
    assert backend.calls == [("set_card_profile", CARD, SPEAKER_PROFILE.name)]
    assert s.text[0] == "Speaker"
    # the card switches: for a moment its output is gone, then the one of the profile is there; the strip stays lit
    # with the volume it showed, and takes no input
    strip.update(AudioState(cards=sound().cards, default_output=None))
    assert s.text == ["Speaker", "50%"]
    strip.update(AudioState(cards=sound(SPEAKER_PROFILE).cards, default_output=None))
    assert s.text == ["Speaker", "50%"]
    assert s.color == Color.CYAN
    await surface.settled()
    assert surface.faders(0)[-1] != 0  # not parked
    strip.on_fader(0.9)
    await settle()
    assert backend.calls == [("set_card_profile", CARD, SPEAKER_PROFILE.name)]
    strip.update(sound(SPEAKER_PROFILE, default=BUDS))
    await settle()
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, SPEAKER)
    assert s.text[0] == "Speaker"
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    assert s.leds[Button.SELECT] == Led.ON

    strip.on_button(Button.SELECT, True)
    await settle()
    # no profile: only the default
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, BUDS)
    strip.update(sound(SPEAKER_PROFILE, default=BUDS))
    assert s.text[0] == "Buds"

    strip.on_button(Button.SELECT, True)
    await settle()
    # around to the first one
    assert backend.calls[-1] == ("set_card_profile", CARD, PHONES_PROFILE.name)
    assert s.text[0] == "Phones"
    strip.update(sound(PHONES_PROFILE, default=BUDS))
    await settle()
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, PHONES)
    assert len(backend.calls) == 5


async def test_two_choices_in_the_same_profile_only_change_the_default(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    line_out = "alsa_output.pci-0000_11_00.4.analog-stereo-2"
    choices = (
        CHOICES[0],
        ChoiceConfig(label="Line", device=line_out, card=CARD, profile=PHONES_PROFILE.name),
    )
    strip = make_choices(surface, env, choices)
    state = sound(buds=False)
    strip.update(
        AudioState(outputs=(*state.outputs, output(line_out, card=CARD)), cards=state.cards, default_output=PHONES)
    )
    strip.on_button(Button.SELECT, True)
    await settle()
    assert backend.calls == [("set_default", Direction.OUTPUT, line_out)]
    assert surface.strips[0].text[0] == "Line"


async def test_a_failed_switch_goes_back(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    strip = make_choices(surface, env)
    s = surface.strips[0]
    strip.update(sound())
    backend.failing = {"set_card_profile"}

    strip.on_button(Button.SELECT, True)
    assert s.text[0] == "Speaker"
    await settle()
    assert s.text[0] == "Phones"
    assert "switch to Speaker: set_card_profile failed" in caplog.text

    # a default that fails goes back as well
    backend.failing = {"set_default"}
    strip.update(sound(default=BUDS))
    strip.on_button(Button.SELECT, True)
    await settle()
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, PHONES)
    assert s.text[0] == "Buds"


async def test_a_press_during_a_switch_goes_on_from_where_it_goes(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env)
    s = surface.strips[0]
    strip.update(sound())
    backend.gate = asyncio.Event()

    strip.on_button(Button.SELECT, True)
    strip.on_button(Button.SELECT, True)
    assert s.text[0] == "Buds"
    backend.gate.set()
    await settle()
    assert backend.calls == [
        ("set_card_profile", CARD, SPEAKER_PROFILE.name),
        ("set_default", Direction.OUTPUT, BUDS),
    ]
    # the card arrives in the profile of the choice it went past: that one does not become the default
    strip.update(sound(SPEAKER_PROFILE, default=None))
    await settle()
    assert len(backend.calls) == 2
    strip.update(sound(SPEAKER_PROFILE, default=BUDS))
    assert s.text[0] == "Buds"


async def test_a_press_back_during_a_switch_switches_the_profile_back(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env)
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, buds=False))
    backend.gate = asyncio.Event()

    # Speaker, Phones, Speaker again before the card left the profile of the speaker: the last one wins
    strip.on_button(Button.SELECT, True)
    strip.on_button(Button.SELECT, True)
    assert surface.strips[0].text[0] == "Speaker"
    backend.gate.set()
    await settle()
    assert backend.calls == [
        ("set_card_profile", CARD, PHONES_PROFILE.name),
        ("set_card_profile", CARD, SPEAKER_PROFILE.name),
    ]


async def test_the_fader_stays_while_the_output_of_a_switch_is_on_its_way(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env)
    # the speaker goes up to 200 %, the phones to 130 %: the same volume is higher on the fader of the phones
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, buds=False, volume=100))
    await asyncio.sleep(1)
    before = surface.faders(0)[-1]

    strip.on_button(Button.SELECT, True)
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, buds=False, volume=100))
    await asyncio.sleep(1)
    assert surface.strips[0].text[0] == "Phones"
    assert surface.faders(0)[-1] == before


async def test_the_strip_follows_a_default_set_elsewhere(surface: RecordingSurface, env: StripEnv) -> None:
    strip = make_choices(surface, env)
    s = surface.strips[0]
    strip.update(sound())
    # headphones that connect become the default
    strip.update(sound(default=BUDS))
    assert s.text[0] == "Buds"
    # a default that is none of them: the one shown last stays
    strip.update(sound(default="hdmi"))
    assert s.text[0] == "Buds"
    assert s.leds[Button.SELECT] == Led.OFF
    # which goes away: the first one there is
    strip.update(sound(default="hdmi", buds=False))
    assert s.text[0] == "Phones"


async def test_select_on_a_choice_that_is_not_the_default_makes_it_the_default(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env)
    strip.update(sound(default="hdmi"))
    strip.on_button(Button.SELECT, True)
    strip.on_button(Button.SELECT, False)
    await settle()
    assert backend.calls == [("set_default", Direction.OUTPUT, PHONES)]


async def test_without_any_choice_there_the_strip_is_absent(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env)
    nothing = AudioState(outputs=(output("hdmi"),), default_output="hdmi")
    strip.update(nothing)

    assert surface.strips[0].text == ["Output", "off"]
    assert strip.meter_targets(nothing) == set()
    strip.on_button(Button.SELECT, True)
    await settle()
    assert backend.calls == []


async def test_a_switch_to_a_device_that_is_not_there_yet_shows_its_name(
    surface: RecordingSurface, env: StripEnv
) -> None:
    choices = (
        ChoiceConfig(device="bluez_output.*"),
        ChoiceConfig(device=SPEAKER, card=CARD, profile=SPEAKER_PROFILE.name),
    )
    strip = make_choices(surface, env, choices)
    strip.update(sound(default=BUDS))
    strip.on_button(Button.SELECT, True)
    assert surface.strips[0].text[0] == "alsa_ou"


async def test_headphones_that_connect_take_over_and_give_back_when_they_leave(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    choices = (*CHOICES[:2], CHOICES[2].model_copy(update={"switch_on_connect": True}))
    strip = make_choices(surface, env, choices)
    # there at the start: no switch, what was the default stays
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    await settle()
    assert backend.calls == []

    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, buds=False))
    await settle()
    assert backend.calls == []
    # they connect: they become the default
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    await settle()
    assert backend.calls == [("set_default", Direction.OUTPUT, BUDS)]
    strip.update(sound(SPEAKER_PROFILE, default=BUDS))
    # they leave (the sound server picked another default meanwhile): back to the speaker
    backend.calls.clear()
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, buds=False))
    await settle()
    assert backend.calls == [("set_default", Direction.OUTPUT, SPEAKER)]

    # chosen by hand while they are there: no way back when they leave
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    await settle()
    strip.update(sound(SPEAKER_PROFILE, default=BUDS))
    strip.choose(1)
    await settle()
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    backend.calls.clear()
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, buds=False))
    await settle()
    assert backend.calls == []


async def test_a_step_through_a_subset_goes_back_to_the_one_of_it_chosen_last(
    surface: RecordingSurface, env: StripEnv
) -> None:
    strip = make_choices(surface, env)
    phones_and_buds = frozenset({0, 2})
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    # none of the subset was the default yet: its first
    assert strip.step(1, phones_and_buds) == 0
    # in it, the next one of it in the order of the file, wrapping around
    strip.update(sound(default=PHONES))
    assert strip.step(1, phones_and_buds) == 2
    strip.update(sound(default=BUDS))
    assert strip.step(1, phones_and_buds) == 0
    assert strip.step(-1, phones_and_buds) == 0
    # from outside it, back to the one of it that was the default last
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    assert strip.step(1, phones_and_buds) == 2
    # one that is not there is left out
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER, buds=False))
    assert strip.step(1, phones_and_buds) == 0
    assert strip.step(1, frozenset({2})) is None
    # a reload keeps the order
    again = make_choices(RecordingSurface(), env)
    again.carry(strip)
    assert again.recent == ["Phones", "Buds", "Speaker"]


async def test_a_pattern_is_a_choice_per_device_that_no_other_choice_names(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    fairbuds = dataclasses.replace(output("bluez_output.CC_DD.1", 40), description="Fairbuds 2")
    choices = (
        CHOICES[0],
        ChoiceConfig(label="Liberty", device=BUDS),
        ChoiceConfig(label="Buds", device="bluez_output.*", switch_on_connect=True),
    )
    strip = make_choices(surface, env, choices)
    state = sound()
    strip.update(state)
    # the Liberty has a choice of its own: the pattern has none yet
    assert strip.options == ("Phones", "Liberty")

    with_fairbuds = dataclasses.replace(state, outputs=(*state.outputs, fairbuds))
    strip.update(with_fairbuds)
    await settle()
    assert strip.options == ("Phones", "Liberty", "Buds")
    # it connected: the strip switches to it, by its own name
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, "bluez_output.CC_DD.1")
    strip.update(dataclasses.replace(with_fairbuds, default_output="bluez_output.CC_DD.1"))
    assert surface.strips[0].text[0] == "Buds"
    assert strip.members("buds") == (2,)
    assert strip.members("Liberty") == (1,)

    # a second one of the pattern: after the first, numbered; one that left stays, not there
    other = dataclasses.replace(output("bluez_output.EE_FF.1", 40), description="JBL Flip 6")
    strip.update(dataclasses.replace(with_fairbuds, outputs=(*state.outputs, other), default_output=PHONES))
    assert strip.options == ("Phones", "Liberty", "Buds", "Buds 2")
    assert strip.available == (0, 1, 3)
    assert strip.members("Buds") == (2, 3)
    assert strip.latest((2, 3)) == 3
    await settle()
    # it connected too
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, "bluez_output.EE_FF.1")


async def test_a_switch_keeps_its_choice_until_the_sound_server_reports_the_new_default(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env)
    s = surface.strips[0]
    strip.update(sound(SPEAKER_PROFILE, default=BUDS))
    assert s.text[0] == "Buds"

    # Select goes to the Phones: the profile first
    strip.make_default()
    await settle()
    assert backend.calls == [("set_card_profile", CARD, PHONES_PROFILE.name)]
    strip.update(sound(PHONES_PROFILE, default=BUDS))
    await settle()
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, PHONES)
    # the default was set, the sound server still reports the old one
    for _ in range(3):
        strip.update(sound(PHONES_PROFILE, default=BUDS))
        assert strip.choice == 0
        assert strip.choosing
        assert s.text[0] == "Phones"
        await asyncio.sleep(0.05)
    strip.update(sound(PHONES_PROFILE, default=PHONES))
    assert strip.choice == 0
    assert not strip.choosing
    assert strip.chosen(0)


async def test_a_switch_that_the_sound_server_never_reports_gives_up_after_the_timeout(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    strip = make_choices(surface, env)
    strip.update(sound(PHONES_PROFILE, default=BUDS))
    strip.choose(0)
    await settle()
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, PHONES)

    await asyncio.sleep(SWITCH_TIMEOUT - 0.1)
    strip.update(sound(PHONES_PROFILE, default=BUDS))
    assert strip.choice == 0
    assert strip.choosing
    await asyncio.sleep(0.2)
    # the strip follows the real default again
    assert not strip.choosing
    assert strip.choice == 2
    assert "did not become the default" in caplog.text


async def test_a_button_chooses_between_two_choices_and_its_led_shows_one(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    look = Look(
        None,
        "cyan",
        buttons={
            Button.SOLO: ButtonSetup("choose:phones,Speaker", led="press"),
            Button.REC: ButtonSetup("choose:Buds", led="choice:Speaker"),
        },
    )
    strip = ChoiceStrip(surface.strips[0], env, ID, Direction.OUTPUT, CHOICES, look)
    s = surface.strips[0]
    strip.update(sound(default=BUDS))
    # from Buds, outside the two: the first of them, as none of them was chosen yet
    strip.on_button(Button.SOLO, True)
    await settle()
    # the card is in the profile of Phones already: only the default
    assert backend.calls == [("set_default", Direction.OUTPUT, PHONES)]
    strip.update(sound(default=PHONES))
    # lit for each of the choices but the first: Phones is the first
    assert (s.leds[Button.SOLO], s.leds[Button.REC]) == (Led.OFF, Led.OFF)
    strip.on_button(Button.SOLO, True)
    await settle()
    assert backend.calls[-1] == ("set_card_profile", CARD, SPEAKER_PROFILE.name)
    strip.update(sound(SPEAKER_PROFILE, default=SPEAKER))
    await settle()
    assert (s.leds[Button.SOLO], s.leds[Button.REC]) == (Led.ON, Led.ON)
    # one choice: switches to it; again changes nothing
    strip.on_button(Button.REC, True)
    await settle()
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, BUDS)
    strip.update(sound(SPEAKER_PROFILE, default=BUDS))
    calls = len(backend.calls)
    strip.on_button(Button.REC, True)
    await settle()
    assert len(backend.calls) == calls


LAPTOP = "alsa_output.pci-0000_00_1f.3.analog-stereo"
PORTS = (
    ChoiceConfig(label="Speaker", device=LAPTOP, port="analog-output-speaker"),
    # by its description
    ChoiceConfig(label="Phones", device=LAPTOP, port="Headphones", max_volume=80, switch_on_connect=True),
    ChoiceConfig(label="Buds", device="bluez_output.*"),
)


def laptop(port: str = "speaker", plugged: bool | None = True, default: str = LAPTOP, buds: bool = False) -> AudioState:
    """A laptop: one output with the ports of its speakers and its headphone jack."""
    device = dataclasses.replace(
        output(LAPTOP, 50),
        ports=(
            Port("analog-output-speaker", "Speakers"),
            Port("analog-output-headphones", "Headphones", plugged),
        ),
        port=f"analog-output-{port}",
    )
    return AudioState(outputs=(device, *((output(BUDS, 30),) if buds else ())), default_output=default)


async def test_select_switches_between_the_ports_of_one_output(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, PORTS)
    s = surface.strips[0]
    strip.update(laptop())
    assert (s.text[0], strip.available, strip.choice_devices) == ("Speaker", (0, 1), (LAPTOP, LAPTOP))
    assert strip.choice_ports == ("analog-output-speaker", "analog-output-headphones")

    strip.on_button(Button.SELECT, True)
    await settle()
    # the output is the default already: until it reports the port, the switch is on its way
    assert backend.calls == [
        ("set_device_port", Direction.OUTPUT, LAPTOP, "analog-output-headphones"),
        ("set_default", Direction.OUTPUT, LAPTOP),
    ]
    strip.update(laptop())
    assert (s.text[0], strip.choosing) == ("Phones", True)
    strip.update(laptop("headphones"))
    assert (s.text[0], strip.choosing, strip.volume_range()) == ("Phones", False, (0, 80))
    assert s.leds[Button.SELECT] == Led.ON
    assert strip.recent == ["Speaker", "Phones"]

    # and back by hand, with the headphones still plugged in
    strip.on_button(Button.SELECT, True)
    await settle()
    assert backend.calls[2] == ("set_device_port", Direction.OUTPUT, LAPTOP, "analog-output-speaker")


async def test_from_another_output_the_port_comes_before_the_default(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, PORTS)
    strip.update(laptop(default=BUDS, buds=True))
    assert surface.strips[0].text[0] == "Buds"

    strip.choose(1)
    await settle()
    assert [call[0] for call in backend.calls] == ["set_device_port", "set_default"]
    # the port alone is not the choice yet
    strip.update(laptop("headphones", default=BUDS, buds=True))
    assert strip.choosing
    strip.update(laptop("headphones", buds=True))
    assert (strip.choosing, strip.choice) == (False, 1)


async def test_the_strip_follows_a_port_the_sound_server_switches(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    choices = (PORTS[0], PORTS[1].model_copy(update={"switch_on_connect": False}))
    strip = make_choices(surface, env, choices)
    strip.update(laptop(plugged=False))
    # nothing in the jack: not there
    assert strip.available == (0,)
    strip.update(laptop("headphones"))
    assert surface.strips[0].text[0] == "Phones"
    strip.update(laptop(plugged=False))
    await settle()
    assert surface.strips[0].text[0] == "Speaker"
    assert backend.calls == []


async def test_a_plug_takes_over_from_bluetooth_and_gives_back(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, PORTS)
    strip.update(laptop(plugged=False, default=BUDS, buds=True))

    strip.update(laptop("headphones", default=BUDS, buds=True))
    await settle()
    # the sound server switched the port by itself
    assert backend.calls == [("set_default", Direction.OUTPUT, LAPTOP)]
    strip.update(laptop("headphones", buds=True))
    assert surface.strips[0].text[0] == "Phones"
    # pulled out, the port still the active one for a moment
    strip.update(laptop("headphones", plugged=False, buds=True))
    await settle()
    assert backend.calls[-1] == ("set_default", Direction.OUTPUT, BUDS)


async def test_next_shows_another_output_but_no_other_port(surface: RecordingSurface, env: StripEnv) -> None:
    strip = make_choices(surface, env, PORTS)
    strip.update(laptop(buds=True))

    strip.show_next()
    assert surface.strips[0].text[0] == "Buds"
    strip.update(laptop())
    strip.show_next()
    assert surface.strips[0].text[0] == "Speaker"


def muted(state: AudioState, *names: str) -> AudioState:
    """The state with these outputs muted, and only these."""
    outputs = tuple(dataclasses.replace(device, muted=device.name in names) for device in state.outputs)
    return dataclasses.replace(state, outputs=outputs)


async def test_a_shared_mute_goes_to_the_next_output_before_it_is_the_default(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, shared_mute=True)
    strip.update(muted(sound(), PHONES))
    strip.choose(2)
    await settle()
    assert backend.calls == [("set_device_mute", Direction.OUTPUT, BUDS, True), ("set_default", Direction.OUTPUT, BUDS)]
    # shown muted all the way
    assert surface.strips[0].leds[Button.MUTE] == Led.ON
    strip.update(muted(sound(default=BUDS), PHONES, BUDS))

    # unmuted there, and back: the phones are still muted from before
    strip.on_button(Button.MUTE, True)
    await settle()
    # a state from before the press changes nothing
    strip.update(muted(sound(default=BUDS), PHONES, BUDS))
    strip.update(muted(sound(default=BUDS), PHONES))
    backend.calls.clear()
    strip.choose(0)
    await settle()
    assert backend.calls == [
        ("set_device_mute", Direction.OUTPUT, PHONES, False),
        ("set_default", Direction.OUTPUT, PHONES),
    ]


async def test_a_shared_mute_goes_with_a_switch_of_the_profile(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, shared_mute=True)
    strip.update(muted(sound(), PHONES))
    strip.choose(1)
    await settle()
    # the switch of the profile makes the new output the default itself
    assert backend.calls == [("set_card_profile", CARD, SPEAKER_PROFILE.name, True)]


async def test_a_shared_mute_follows_what_others_switch_and_mute(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, shared_mute=True)
    strip.update(sound())
    # muted in another program: the strip is muted
    strip.update(muted(sound(), PHONES))
    assert backend.calls == []
    # the sound server switches: the strip mutes the new default, once
    strip.update(muted(sound(default=BUDS), PHONES))
    await settle()
    strip.update(muted(sound(default=BUDS), PHONES))
    await settle()
    assert backend.calls == [("set_device_mute", Direction.OUTPUT, BUDS, True)]
    assert surface.strips[0].leds[Button.MUTE] == Led.ON
    strip.update(muted(sound(default=BUDS), BUDS))
    # and unmuted in another program
    strip.update(sound(default=BUDS))
    await settle()
    assert len(backend.calls) == 1
    assert surface.strips[0].leds[Button.MUTE] == Led.OFF


async def test_a_mute_the_output_does_not_take_is_given_up(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, shared_mute=True)
    strip.update(muted(sound(), PHONES))
    strip.update(sound(default=BUDS))
    await asyncio.sleep(SWITCH_TIMEOUT + 0.1)
    assert backend.calls == [("set_device_mute", Direction.OUTPUT, BUDS, True)]
    # it shows what is so
    assert surface.strips[0].leds[Button.MUTE] == Led.OFF


async def test_a_mute_during_a_switch_that_fails_goes_to_the_output_before(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, shared_mute=True)
    strip.update(sound())
    strip.choose(2)
    await settle()
    strip.on_button(Button.MUTE, True)
    await settle()
    strip.update(muted(sound(), BUDS))
    backend.calls.clear()
    # the buds never become the default
    await asyncio.sleep(SWITCH_TIMEOUT + 0.1)
    assert backend.calls == [("set_device_mute", Direction.OUTPUT, PHONES, True)]


async def test_a_reload_keeps_the_shared_mute(surface: RecordingSurface, env: StripEnv, backend: FakeBackend) -> None:
    strip = make_choices(surface, env, shared_mute=True)
    strip.update(muted(sound(), PHONES))
    again = make_choices(RecordingSurface(), env, shared_mute=True)
    again.carry(strip)
    again.update(muted(sound(default=BUDS), PHONES))
    await settle()
    assert backend.calls == [("set_device_mute", Direction.OUTPUT, BUDS, True)]


async def test_the_ports_of_an_output_share_the_mute_after_the_switch_of_the_port(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = make_choices(surface, env, PORTS, shared_mute=True)
    strip.update(muted(laptop(), LAPTOP))
    strip.choose(1)
    await settle()
    assert [call[0] for call in backend.calls] == ["set_device_port", "set_device_mute", "set_default"]
