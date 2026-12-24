"""
`init-config` and `check-config`.
"""

import json
import re
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from tests.support.cli import CONFIG, invoke
from xtouch_daemon import cli


def test_check_config_shows_the_channels_and_the_slots(config_file: Path) -> None:
    result = invoke("check-config")

    assert result.exit_code == 0
    assert result.output.splitlines() == [
        f"{config_file}: valid",
        "Channels:",
        "  out: 'Out' the default output (white, rec: recording, solo: off, encoder: balance)",
        "  mic: input mic (white, no meter, rec: off, solo: muted, encoder: balance)",
        "  browser: 'Browser' applications brave, firefox (yellow, rec: recording, solo: off, encoder: media)",
        "  lights: 'Lights' Home Assistant, entities *.*_lights_* (white)",
        "  desk: Home Assistant, entities *.*_desk_* (blue)",
        "What the slots show:",
        "when     1    2    3        4  5       6     7-8",
        "default  out  mic  browser  -  lights  desk  auto",
    ]


def test_check_config_describes_the_channels(tmp_path: Path) -> None:
    path = tmp_path / "flow.toml"
    path.write_text(
        '[channel.out]\ntype = "output"\nchoices = [{ label = "Phones", device = "a" },'
        ' { label = "Speaker", device = "b" }, { device = "bluez_output.*" }]\n'
        '[channel.buds]\ntype = "output"\ndevice = "bluez_output.*"\n'
        '[channel.video]\ntype = "apps"\nmatch = ["@video", "netflix"]\nlabel = "Video"\n'
        '[slots]\n1 = "out"\n2 = "buds if present"\n3 = "video"\n'
    )
    lines = invoke("check-config", "-c", str(path)).output.splitlines()
    assert lines[1] == "Channels:"
    assert lines[2].startswith("  out: output: Phones, Speaker or bluez_output.* (Select switches) (white, rec: ")
    assert lines[3].startswith("  buds: output bluez_output.*, select makes it the default (white, rec: recording")
    assert lines[4].startswith(
        "  video: 'Video' applications @video (vlc, mpv, celluloid, totem, kodi, haruna, clapper, mplayer), netflix ("
    )
    assert "What the slots show:" in lines


def test_check_config_shows_the_programs_of_each_target(tmp_path: Path) -> None:
    path = tmp_path / "screens.toml"
    path.write_text(
        '[channel.screens]\ntype = "custom"\nlabel = "Screens"\n'
        'targets = [{ name = "Left", value = "DisplayPort-1" }, { name = "Right", value = "HDMI 2" }]\n'
        'fader = { set = "b -d {target} -b {value}", watch = "b -d {target} --watch", min = 0.1, max = 1 }\n'
        'color = { watch = "theme --watch" }\nselect = { press = "next" }\n'
        '[channel.out]\ntype = "output"\nmeter = { watch = "load --watch" }\n'
        '[slots]\n1 = "screens"\n2 = "out"\n'
    )
    lines = invoke("check-config", "-c", str(path)).output.splitlines()
    assert lines[2].startswith("  screens: 'Screens' custom for Left, Right (color: watch: theme --watch, fader: ")
    assert lines[3:5] == [
        "    Left: fader.set b -d DisplayPort-1 -b '{value}'; fader.watch b -d DisplayPort-1 --watch",
        "    Right: fader.set b -d 'HDMI 2' -b '{value}'; fader.watch b -d 'HDMI 2' --watch",
    ]
    # the bindings of audio strips, with what the type does
    assert lines[5].startswith("  out: the default output (white, meter: from 0 to 100, watch: load --watch, ")


def test_check_config_reports_errors(tmp_path: Path) -> None:
    path = tmp_path / "broken.toml"
    path.write_text("[behavior]\nmax_volume = 300\n")

    result = CliRunner().invoke(cli.main, ["check-config", "--config", str(path)])

    assert result.exit_code == 1
    assert "behavior.max_volume" in result.output


def test_init_config_writes_the_example(config_home: Path) -> None:
    result = invoke("init-config")

    assert result.exit_code == 0
    assert f"Wrote {config_home}" in result.output
    output = invoke("check-config").output
    assert output.startswith(f"{config_home}: valid")
    assert "What the slots show:" in output


OLD = """[[strip]]
type = "output"
label = "Speaker"

[[strip]]
type = "output"
device = "buds"
label = "Speaker"
collapse = true

[[layout]]
name = "gaming"
"""


def test_init_config_does_not_overwrite_without_force(config_file: Path) -> None:
    result = CliRunner().invoke(cli.main, ["init-config"])
    assert result.exit_code == 1
    assert "--force" in result.output
    assert config_file.read_text() == CONFIG

    assert invoke("init-config", "--force").exit_code == 0
    assert config_file.read_text() != CONFIG


def test_check_config_as_json(config_file: Path, tmp_path: Path) -> None:
    data = json.loads(invoke("check-config", "--json").output)

    assert data["valid"] is True
    assert data["file"] == str(config_file)
    assert data["channels"]["out"]["type"] == "output"
    assert data["outcomes"][0]["slots"] == ["out", "mic", "browser", "-", "lights", "desk", "auto", "auto"]
    # a mistake is JSON too, and fails
    broken = tmp_path / "broken.toml"
    broken.write_text("x =")
    result = invoke("check-config", "--json", "-c", str(broken))
    assert result.exit_code == 1
    assert json.loads(result.output)["valid"] is False


LIVE = """
[channel.out]
type = "output"
choices = [
  { label = "Speaker", device = "speakr" },
  { label = "Digital", device = "digital", card = "alsa_card.pci", profile = "off" },
  { label = "Optical", device = "optical", card = "alsa_card.pci", profile = "iec958" },
  { label = "Usb", device = "usb", card = "usb_card", profile = "a" },
  { label = "Jack", device = "buds", port = "headphones" },
]

[channel.browser]
type = "apps"
match = ["brave"]
label = "Web"

[slots]
1 = "out"
2 = ["browser", "auto"]
"""


@pytest.mark.usefixtures("audio")
def test_check_config_live_tells_what_is_not_there_and_what_has_no_channel(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text(LIVE)
    found = json.loads(invoke("check-config", "-c", str(path), "--live", "--json").output)["live"]
    assert [(each["kind"], each["message"]) for each in found] == [
        ("no_device", "out: choice 'Speaker': device speakr matches no output now (did you mean speaker?)"),
        # Digital: its device comes when Select switches the card to the profile off
        ("no_profile", "out: choice 'Optical': alsa_card.pci has no profile iec958"),
        ("no_card", "out: choice 'Usb': card usb_card matches no sound card now"),
        ("no_port", "out: choice 'Jack': buds has no port headphones"),
        ("device_without_channel", "output speaker (speaker description) has no channel of its own; no slot shows it"),
        ("device_without_channel", "input mic (mic description) has no channel of its own; no slot shows it"),
        ("app_without_channel", "WEBRTC VoiceEngine (part of @voip) plays and has no channel; goes to an auto slot"),
    ]
    assert "This machine:\n  out: choice 'Speaker'" in invoke("check-config", "-c", str(path), "--live").output


def test_check_config_diff_tells_what_changes(tmp_path: Path) -> None:
    before = tmp_path / "before.toml"
    before.write_text(LIVE)
    after = tmp_path / "config.toml"
    after.write_text(
        LIVE.replace('2 = ["browser", "auto"]', '2 = ["auto"]\n3 = ["browser if gaming", "-"]').replace(
            '{ label = "Speaker", device = "speakr" }', '{ label = "Speaker", device = "speakr", max_volume = 150 }'
        )
        + '[channel.mic]\ntype = "input"\n[state.gaming]\nmode = true\n'
    )
    lines = invoke("check-config", "-c", str(after), "--diff", str(before)).output.splitlines()
    assert lines[lines.index(f"Changes against {before}:") :] == [
        f"Changes against {before}:",
        "  channel mic added",
        "  channel out changed: choices[Speaker].max_volume",
        "  slot 2 browser -> auto, slot 3 auto -> -: when default",
        "  new, shows out, auto, browser, auto, auto, auto, auto, auto: when gaming",
    ]
    diff = json.loads(invoke("check-config", "-c", str(after), "--diff", str(before), "--json").output)["diff"]
    assert diff["channels"] == {
        "added": ["mic"],
        "removed": [],
        "changed": ["out"],
        "options": {"out": ["choices[Speaker].max_volume"]},
    }
    assert diff["outcomes"][0] | {"before": None, "after": None} == {
        "label": "default",
        "mode": "default",
        "on": [],
        "flipped": [],
        "before": None,
        "after": None,
        "slots": [2, 3],
    }


def test_the_agent_guide_names_only_commands_and_options_there_are() -> None:
    guide = invoke("agent-guide").output
    used = re.findall(r"`xtouch-daemon ([a-z][a-z-]*)([^`]*)`", guide)
    assert len(used) > 10
    for name, args in used:
        command = cli.main.get_command(click.Context(cli.main), name)
        assert command is not None, name
        options = _options(command)
        for option in re.findall(r"(?<!\S)--?[a-z][a-z-]*", args):
            assert option in options, f"{name} {option}"


def test_presets_finds_the_presets_that_take_an_application() -> None:
    assert invoke("presets", "Spotify").output.splitlines()[0] == "@music: Music players"
    data = json.loads(invoke("presets", "@browsers", "--json").output)
    assert [preset["preset"] for preset in data["presets"]] == ["@browsers"]
    result = CliRunner().invoke(cli.main, ["presets", "my-own-app"])
    assert result.exit_code == 1
    assert 'match = ["my-own-app"]' in result.output


def _options(command: click.Command) -> set[str]:
    """The options of a command and of its subcommands (`channel NAME choose --toggle`)."""
    found = {"-h", "--help", *(option for param in command.params for option in getattr(param, "opts", ()))}
    for sub in getattr(command, "commands", {}).values():
        found |= _options(sub)
    return found
