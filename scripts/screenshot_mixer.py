"""
Screenshots of the mixer (`xtouch-mixer`) with demo data, rendered offscreen: the full window with the daemon's
channels (and the details of an output open), the window without a daemon, and the compact window. Nothing of the
machine is used: no daemon, sound server or settings of the user.

    uv run --extra gui python scripts/screenshot_mixer.py [OUT_DIR]   (default: docs/images)
"""

import asyncio
import os
import sys
import tempfile
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "images"
SCALE = 2
"""Device pixels per pixel: sharp on screens with a high density, and on GitHub."""


def demo_audio() -> Any:
    from xtouch_daemon.audio.model import (
        AudioFormat,
        AudioState,
        Capture,
        Card,
        Device,
        Direction,
        Port,
        Profile,
        Stream,
    )

    stereo = ("front-left", "front-right")
    float32 = AudioFormat(2, 48000, "F32LE")

    phones = "alsa_output.pci-0000_11_00.4.analog-stereo"
    buds = "bluez_output.AC_80_0A_12_34_56.1"
    hdmi = "alsa_output.pci-0000_0b_00.1.hdmi-stereo"
    mic = "alsa_input.usb-RODE_NT-USB-00.analog-stereo"
    return AudioState(
        outputs=(
            Device(
                phones,
                "Family 17h HD Audio",
                Direction.OUTPUT,
                64,
                False,
                True,
                card="alsa_card.pci-0000_11_00.4",
                balance=0.0,
                ports=(
                    Port("analog-output-headphones", "Headphones", True),
                    Port("analog-output-lineout", "Line Out", None),
                ),
                port="analog-output-headphones",
                channels=(0.64, 0.64),
                positions=stereo,
                format=AudioFormat(2, 48000, "S32LE"),
            ),
            Device(
                buds, "Fairbuds XL", Direction.OUTPUT, 45, False, True, card="bluez_card.AC_80_0A_12_34_56", balance=0.0
            ),
            Device(
                hdmi,
                "LG Ultrafine (HDMI)",
                Direction.OUTPUT,
                100,
                True,
                False,
                card="alsa_card.pci-0000_0b_00.1",
                balance=0.0,
            ),
        ),
        inputs=(
            Device(mic, "NT-USB Microphone", Direction.INPUT, 72, False, True, card="alsa_card.usb-RODE", balance=0.0),
        ),
        streams=(
            Stream(
                412,
                "Firefox",
                "firefox",
                80,
                False,
                False,
                0.0,
                sink="xtouch_loudness_browser",
                media="lofi hip hop radio – beats to relax",
            ),
            # follows the default output
            Stream(
                418,
                "Spotify",
                "spotify",
                95,
                False,
                False,
                -0.26,
                sink=phones,
                media="Daft Punk – Veridis Quo",
                channels=(0.95, 0.7),
                positions=stereo,
                format=float32,
                pinned=False,
            ),
            # pinned to an output
            Stream(431, "Discord", "Discord", 55, False, False, 0.0, sink=buds, media="Voice", pinned=True),
            Stream(440, "Steam", "steam", 30, True, True, 0.0, sink=phones, media="Counter-Strike 2", pinned=True),
        ),
        captures=(Capture(501, "Discord", "Discord", mic, Direction.INPUT, False, 100, False, "Voice", pinned=False),),
        cards=(
            Card(
                "alsa_card.pci-0000_11_00.4",
                "output:analog-stereo+input:analog-stereo",
                (
                    Profile("output:analog-stereo+input:analog-stereo", "Analog Stereo Duplex"),
                    Profile(
                        "output:iec958-stereo+input:analog-stereo",
                        "Digital Stereo (IEC958) Output + Analog Stereo Input",
                    ),
                    Profile("off", "Off"),
                ),
                "Family 17h HD Audio",
            ),
            Card(
                "bluez_card.AC_80_0A_12_34_56",
                "a2dp-sink",
                (
                    Profile("a2dp-sink", "High Fidelity Playback (A2DP Sink, codec AAC)"),
                    Profile("headset-head-unit", "Headset Head Unit (HSP/HFP, codec mSBC)"),
                ),
                "Fairbuds XL",
            ),
        ),
        default_output=phones,
        default_input=mic,
    )


def _ended() -> Any:
    from xtouch_daemon.audio.model import Stream

    return Stream(450, "VLC", "vlc", 80, False, False, 0.0, media="Film")


ENDED = _ended()


def demo_daemon() -> Any:
    from xtouch_daemon.gui.domain.mixer import DaemonView
    from xtouch_daemon.live.messages import ButtonView, ChannelView, KnownDevice, StripState

    def lcd(color: str, top: str, bottom: str, meter: int = 0, mute: bool = False) -> StripState:
        return StripState(
            color,
            (top, bottom),
            {"rec": "off", "solo": "off", "mute": "on" if mute else "off", "select": "off"},
            0,
            "dot",
            0.5,
            False,
            meter,
        )

    channels = (
        ChannelView(
            "main_output",
            ("Phones", "Speaker", "Liberty", "Fairbud"),
            ("Phones", "Speaker", "Fairbud"),
            "Phones",
            kind="output",
            label="Phones",
            color="cyan",
            volume=64,
            muted=False,
            devices=("alsa_output.pci-0000_11_00.4.analog-stereo",),
            name="Main",
            # Speaker is another profile of the card, Liberty isn't connected: only in the dropdown
            choice_devices=("alsa_output.pci-0000_11_00.4.analog-stereo", "", "", "bluez_output.AC_80_0A_12_34_56.1"),
            choice_patterns=(
                "alsa_output.pci-0000_11_00.4.analog-stereo",
                "alsa_output.pci-0000_11_00.4.iec958-stereo",
                "Liberty*",
                "bluez_output.*",
            ),
        ),
        ChannelView(
            "browser",
            kind="apps",
            label="Browser",
            color="blue",
            volume=80,
            muted=False,
            streams=(412,),
            loudness=True,
            loudness_profile="movies",
        ),
        ChannelView("music", kind="apps", label="Music", color="green", volume=95, muted=False, streams=(418,)),
        ChannelView(
            "voip",
            kind="apps",
            label="VoIP",
            color="yellow",
            volume=55,
            muted=False,
            streams=(431,),
            loudness=False,
            loudness_profile="speech",
        ),
        ChannelView(
            "mic",
            ("Rode", "Headset"),
            ("Rode",),
            "Rode",
            kind="input",
            label="Mic",
            color="red",
            volume=72,
            muted=False,
            devices=("alsa_input.usb-RODE_NT-USB-00.analog-stereo",),
            max_volume=100,  # its fader ends at 100 %: its bar takes no more than that, its input's goes on
        ),
        # the brightness of a screen, with programs of your own: no sound
        ChannelView(
            "screen",
            kind="custom",
            label="Screen",
            color="white",
            name="Screen",
            value=0.72,
            value_min=0.3,
            value_max=1.0,
            value_text="72%",
            value_format="{value:.0%}",
            level=0.72,
            buttons=(ButtonView("mute", "Runs a program of your own."),),
        ),
    )
    strips = (
        lcd("cyan", "Main", "Phones", 7),
        lcd("blue", "Browser", "80%", 9),
        lcd("green", "Music", "95%", 10),
        lcd("yellow", "VoIP", "55%", 4),
        lcd("magenta", "Steam", "muted", 0, mute=True),
        lcd("off", "", ""),
        lcd("off", "", ""),
        lcd("red", "Mic", "72%", 6),
    )
    shown = {"main_output": 1, "browser": 2, "music": 3, "voip": 4, "app:Steam": 5, "mic": 8}
    # the digital output of the card, remembered from when the card was in its profile
    digital = KnownDevice(
        "alsa_output.pci-0000_11_00.4.iec958-stereo",
        "Family 17h HD Audio Digital",
        "output",
        "alsa_card.pci-0000_11_00.4",
        "output:iec958-stereo",
        0.0,
        45,
        False,
    )
    return DaemonView(channels, shown, strips, acts=True, mixes=True, known=(digital,), customs=True)


LEVELS = {
    "c:main_output": 8,
    "c:browser": 9,
    "c:music": 10,
    "c:voip": 5,
    "c:mic": 6,
    "s:412": 9,
    "s:418": 14,
    "s:431": 5,
    "r:501": 6,
    "o:alsa_output.pci-0000_11_00.4.analog-stereo": 8,
    "o:bluez_output.AC_80_0A_12_34_56.1": 4,
    "i:alsa_input.usb-RODE_NT-USB-00.analog-stereo": 6,
}


class DemoBackend:
    """The sound server of the demo: it tells the state once; changes do nothing."""

    def __init__(self, audio: Any) -> None:
        self.audio = audio

    async def run(self, on_state: Callable[[Any], None]) -> None:
        on_state(self.audio)
        await asyncio.Event().wait()

    def __getattr__(self, name: str) -> Callable[..., Any]:
        async def nothing(*args: Any) -> None:
            pass

        return nothing


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="xtouch-mixer-shots-") as home:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ["QT_SCALE_FACTOR"] = str(SCALE)
        os.environ["XDG_CONFIG_HOME"] = home
        os.environ["XDG_RUNTIME_DIR"] = home
        shoot(Path(home), out)


def shoot(home: Path, out: Path) -> None:
    from PyQt6.QtCore import QCoreApplication, QSettings
    from PyQt6.QtWidgets import QApplication

    from xtouch_daemon.gui.domain.tokens import Motion
    from xtouch_daemon.gui.quick.engine import make_engine
    from xtouch_daemon.gui.quick.mixer.app import close_mixer_window, load_mixer_window
    from xtouch_daemon.gui.quick.mixer.backend import Mixer, MixerDeps
    from xtouch_daemon.gui.quick.theme import Theme

    Motion.enabled = False
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(home / "settings"))
    QCoreApplication.setOrganizationName("xtouch-daemon")
    QCoreApplication.setApplicationName("xtouch-daemon-gui")
    app = QApplication(sys.argv[:1])
    audio = demo_audio()
    shots = [
        # the details of the headphones open: port, card profile, balance, decibels
        ("xtouch-mixer.png", demo_daemon(), False, (1180, 1120), "o:alsa_output.pci-0000_11_00.4.analog-stereo"),
        # the details of a stream with its channels unlocked: a bar each, and its format
        ("xtouch-mixer-plain.png", None, False, (1180, 1060), "s:418"),
        ("xtouch-mixer-compact.png", demo_daemon(), True, (560, 640), ""),
    ]
    for name, daemon, compact, (width, height), expanded in shots:
        mixer = Mixer(MixerDeps(lambda: DemoBackend(audio), home / "no-daemon.sock"))  # pyright: ignore[reportArgumentType]
        mixer.setCompact(compact)
        mixer.setMeters(True)
        engine = make_engine(Theme())
        window = load_mixer_window(mixer, engine)
        if name == "xtouch-mixer.png":
            # a player whose stream just ended: its row stays a while, with the time left
            mixer._audio_changed(replace(audio, streams=(*audio.streams, ENDED)))
        mixer._audio_changed(audio)
        mixer._daemon_changed(daemon)
        if expanded:
            mixer.toggleDetails(expanded)
            if expanded == "s:418":
                mixer.toggleChannels(expanded)
        window.resize(width, height)
        window.show()
        settle(app)
        bank = find(window, "bank")
        for index in range(len(mixer._strips.rows)):
            mixer.showing(mixer._strips.rows[index][0], True)
        mixer._levels_came(dict(LEVELS))
        settle(app)
        del bank
        image = window.grabWindow()
        image.save(str(out / name))
        print(out / name)
        close_mixer_window(engine, mixer)


def find(window: Any, name: str) -> Any:
    stack = [window.contentItem()]
    while stack:
        item = stack.pop()
        if item.objectName() == name:
            return item
        stack.extend(item.childItems())
    raise LookupError(name)


def settle(app: Any, seconds: float = 0.4) -> None:
    import time

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
