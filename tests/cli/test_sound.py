"""
`list-devices` and `list-apps`.
"""

import pytest

from tests.support.cli import invoke


@pytest.mark.usefixtures("audio")
def test_list_devices_marks_the_defaults() -> None:
    lines = invoke("list-devices").output.splitlines()

    assert lines == [
        "Outputs:",
        "  * speaker",
        "      speaker description, 50%, running",
        "    buds",
        "      buds description, 30%, muted",
        "Inputs:",
        "  * mic",
        "      mic description, 80%",
        "Profiles of alsa_card.pci, Family 17h/19h HD Audio Controller (speaker):",
        "  * output:analog-stereo",
        "      Analog Stereo Output",
        "    off",
        "      Off",
        "Profiles of bluez_card.buds:",
        "  * a2dp-sink",
        "      High Fidelity Playback",
    ]


@pytest.mark.usefixtures("audio", "config_file")
def test_list_apps_tells_which_channel_or_slot_takes_each_application() -> None:
    lines = invoke("list-apps").output.splitlines()

    assert lines == [
        "  Brave (@browsers)  binary: brave, 100%",
        "      goes to channel browser (Browser)",
        "  WEBRTC VoiceEngine (shown as 'Discord') (@voip)  binary: Discord, 60%, paused",
        "      goes to an auto slot",
        "  speech-dispatcher-espeak  binary: -, 100%",
        "      goes to ignored",
    ]


@pytest.mark.usefixtures("audio")
def test_list_devices_prints_the_snippet() -> None:
    assert invoke("list-devices", "--snippet").output.startswith(
        '[channel.output_speaker_description]\ntype = "output"'
    )
