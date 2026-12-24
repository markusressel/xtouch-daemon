"""
The configuration file: its sections, the options of channels and their checks.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.support.config import MQTT, errors_of
from xtouch_daemon.config.audio_strips import AppsStripConfig, DeviceStripConfig
from xtouch_daemon.config.buttons import ButtonConfig, ButtonSetup
from xtouch_daemon.config.files import (
    default_config_path,
    example_config,
    load_config,
    parse_config,
)
from xtouch_daemon.config.sections import DeviceConfig
from xtouch_daemon.config.values import Pace

FULL = """
[device]
name = "X-Touch-Ext"

[behavior]
max_volume = 120
encoder_step = 2
reset_volume = 80
meters = false

[aliases]
"WEBRTC VoiceEngine" = "Discord"

[channel.out]
type = "output"
device = "alsa_output.analog"
label = "Speaker"
color = "cyan"
select = false

[channel.voip]
type = "apps"
match = ["discord", "mumble"]
label = "VoIP"
color = "off"
meter = false

[slots]
1 = "out"
2 = "voip"
"""


def channel(options: str, name: str = "c") -> str:
    """A file with one channel of these options."""
    return f"[channel.{name}]\n{options}"


def test_reads_every_option():
    config = parse_config(FULL)

    assert config.behavior.max_volume == 120
    assert config.behavior.encoder_step == 2
    assert config.behavior.reset_volume == 80
    assert not config.behavior.meters
    assert config.aliases == {"WEBRTC VoiceEngine": "Discord"}
    assert config.slots.channels["out"] == DeviceStripConfig(
        type="output", device=("alsa_output.analog",), label="Speaker", color="cyan", select=ButtonConfig(press="off")
    )
    assert config.slots.channels["voip"] == AppsStripConfig(
        type="apps", match=("discord", "mumble"), label="VoIP", color="off", meter=False
    )


def test_an_empty_file_is_the_defaults():
    config = parse_config("")
    assert config.device.name == "X-Touch-Ext"
    assert config.behavior.max_volume == 130


def test_invalid_toml_names_the_file():
    assert errors_of("[device").startswith("config.toml is not valid TOML: ")


@pytest.mark.parametrize(
    ("text", "location"),
    [
        ("[behavior]\nmax_volume = 201", "behavior.max_volume"),
        ("[behavior]\nmax_volume = 99", "behavior.max_volume"),
        ("[behavior]\nencoder_step = 0", "behavior.encoder_step"),
        ("[behavior]\nreset_volume = 201", "behavior.reset_volume"),
        ("[behavior]\nreset_volume = 140", "behavior"),
        # a typo in an option name
        ("[behavior]\nmax_volum = 120", "behavior.max_volum"),
        ('[aliases]\nBrave = "Browser!!"', "aliases.Brave"),
        # what is gone with strips and layouts
        ('[[strip]]\ntype = "auto"\n', "strip"),
        ("[behavior]\nauto_hold = 2", "behavior.auto_hold"),
        (channel('type = "output"\nlabel = "Lautsprecher"'), "channel.c: label"),
        (channel('type = "output"\nlabel = "Grüße"'), "channel.c: label"),
        (channel('type = "apps"\nmatch = ["x"]\nlabel = "A"\ncolor = "pink"'), "channel.c: color"),
        (channel('type = "apps"\nmatch = ["discord"]'), "channel.c: label"),
        (channel('type = "fader"'), "channel.c.type"),
        ('[slots]\n1 = [{ show = "auto", color = "pink" }]\n', "slots.1[0]: color"),
    ],
)
def test_errors_name_the_option(text: str, location: str):
    message = errors_of(text)
    assert message.startswith("config.toml has errors:\n")
    assert f"\n  {location}: " in message


def test_loads_the_file(tmp_path: Path):
    path = tmp_path / "config.toml"
    text = '[channel.out]\ntype = "output"\n[slots]\n1 = "out"\n'
    path.write_text(text)
    assert load_config(path) == parse_config(text)


def test_without_a_file_at_the_default_path_it_is_the_example(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert load_config() == parse_config(example_config())

    default_config_path().parent.mkdir()
    default_config_path().write_text("[behavior]\nencoder_step = 3")
    assert load_config().behavior.encoder_step == 3


def test_a_device_channel_takes_one_device_or_several() -> None:
    config = parse_config(channel('type = "output"\ndevice = ["bluez_output.*", "Speaker"]\n'))
    assert config.slots.channels["c"] == DeviceStripConfig(type="output", device=("bluez_output.*", "Speaker"))
    assert DeviceStripConfig.model_validate({"type": "output", "device": "speaker"}).device == ("speaker",)

    assert "channel.c: device: an empty device name" in errors_of(
        channel('type = "output"\ndevice = ["speaker", " "]\n')
    )


def test_a_device_channel_switches_between_two_or_more_profiles_with_rec() -> None:
    analog = '[[channel.c.profiles]]\nlabel = "Analog"\nprofile = "output:analog-stereo"\n'
    profiles = analog + '[[channel.c.profiles]]\nlabel = "Digital"\nprofile = "Digital Stereo (IEC958) Output"\n'
    strip = channel('type = "output"\ndevice = "alsa_output.*"\n')
    config = parse_config(strip + profiles)
    assert [p.label for p in config.slots.channels["c"].profiles] == ["Analog", "Digital"]  # type: ignore[union-attr]

    assert "channel.c: profiles: at least two to switch between" in errors_of(strip + analog)
    # Rec switches them; an indicator of its own replaces the profile on its LED
    rec = parse_config(strip.replace("\ndevice", '\nrec = "playing"\ndevice') + profiles).slots.channels["c"]
    assert rec.button("rec") == ButtonSetup("profile", led="playing")  # type: ignore[union-attr]
    assert "channel.c: profiles.0.label" in errors_of(strip + profiles.replace('"Analog"', '"Analog Stereo"'))


def test_choices_share_a_device_only_by_its_ports() -> None:
    speaker = '[[channel.c.choices]]\nlabel = "Speaker"\ndevice = "laptop"\nport = "speaker"\n'
    phones = '[[channel.c.choices]]\nlabel = "Phones"\ndevice = "laptop"\n'
    strip = channel('type = "output"\n')
    parse_config(strip + speaker + phones + 'port = "Headphones"\n')

    # without a port, it would be the speakers and the headphones at once
    assert "another choice has a port of the same device" in errors_of(strip + speaker + phones)
    assert "an empty port name" in errors_of(strip + speaker + phones + 'port = " "\n')


def test_the_fader_or_the_encoder_of_an_audio_channel_in_home_assistant() -> None:
    output = channel('type = "output"\n')
    parse_config(output + 'fader = "homeassistant"\n' + MQTT)

    assert "channel.c: Home Assistant needs an [mqtt] section" in errors_of(output + 'encoder = "homeassistant"\n')
    assert "encoder: with the fader in Home Assistant, the encoder sets the volume" in errors_of(
        output + 'fader = "homeassistant"\nencoder = "balance"\n' + MQTT
    )


def test_each_sequence_has_its_own_pace_at_startup_and_shutdown() -> None:
    # without options: the defaults of each type
    assert DeviceConfig().pace(startup=True) == Pace("sweep", delay=0.08, step=0, fader=0)
    assert DeviceConfig(startup="show").pace(startup=True) == Pace("show", delay=0.06, step=0.03, fader=0.6)
    assert DeviceConfig(shutdown="instant").pace(startup=False) == Pace("instant", 0, 0, 0)
    # the options of one sequence and direction leave the others alone
    device = DeviceConfig(
        startup="curtain",
        shutdown="show",
        startup_curtain_delay=150,
        startup_sweep_delay=10,
        shutdown_show_delay=40,
        shutdown_show_step=20,
        shutdown_show_fader=100,
    )
    assert device.pace(startup=True) == Pace("curtain", delay=0.15, step=0, fader=0)
    assert device.pace(startup=False) == Pace("show", delay=0.04, step=0.02, fader=1.0)
    with pytest.raises(ValidationError):
        DeviceConfig(startup_show_step=5)


def test_the_loudness_profile_of_a_channel_is_one_rec_switches_through() -> None:
    apps = channel('type = "apps"\nmatch = ["brave"]\nlabel = "Web"\nloudness = "on"\n')
    day_night = 'loudness_profiles = ["movies", "night"]\n'
    strip = parse_config(apps + day_night).slots.channels["c"]
    assert strip.loudness_profiles == ("movies", "night")  # type: ignore[union-attr]

    assert "loudness_profile: music is not in loudness_profiles (movies, night)" in errors_of(
        apps + day_night + 'loudness_profile = "music"\n'
    )
    assert "loudness_profiles: each profile once" in errors_of(apps + 'loudness_profiles = ["movies", "movies"]\n')


def test_choose_and_choice_name_choices_of_the_channel() -> None:
    choices = '[channel.out]\ntype = "output"\nchoices = [{ label = "Phones", device = "a" }, { device = "b" }]\n'
    config = parse_config(choices + 'solo = { press = "choose:phones,b", led = "choice:Phones" }\n', "config.toml")
    out = config.slots.channels["out"]
    assert isinstance(out, DeviceStripConfig)
    assert out.button("solo") == ButtonSetup("choose:phones,b", led="choice:Phones")
    assert "solo.press: choose:Phones,Speaker names no choice: Speaker (the choices: Phones, b)" in errors_of(
        choices + 'solo = { press = "choose:Phones,Speaker" }\n'
    )
    assert "rec.led: choice:Phones needs choices" in errors_of(
        '[channel.out]\ntype = "output"\nrec = { led = "choice:Phones" }\n'
    )
