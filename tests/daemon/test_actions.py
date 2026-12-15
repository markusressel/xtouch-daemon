"""
Actions of other programs on the channels (`live.Act`): the reply, and that they run the code of the button.
"""

from dataclasses import replace
from pathlib import Path

from tests.support.audio import FakeBackend, output, stream
from tests.support.hardware import RecordingSurface
from tests.support.strips import ID, build
from tests.support.tasks import settle
from tests.support.watches import ProgramCommands
from xtouch_daemon.audio.loudness import LoudnessFilters
from xtouch_daemon.audio.model import AudioState, Direction
from xtouch_daemon.config.audio_strips import ChoiceConfig
from xtouch_daemon.config.strips import CustomStripConfig
from xtouch_daemon.daemon.actions import act, channel_views
from xtouch_daemon.hardware.protocol import fader_value
from xtouch_daemon.live.messages import Act, ButtonView, ChannelView, Reply
from xtouch_daemon.strips.apps import AppGroupStrip
from xtouch_daemon.strips.base import Look, StripController, StripEnv
from xtouch_daemon.strips.custom import CustomStrip
from xtouch_daemon.strips.device import ChoiceStrip

CHOICES = (
    ChoiceConfig(label="Phones", device="phones"),
    ChoiceConfig(label="Speaker", long_label="Speakers", device="speaker"),
    ChoiceConfig(label="Buds", device="buds"),
)


def sound(default: str, buds: bool = True) -> AudioState:
    devices = ("phones", "speaker", "buds") if buds else ("phones", "speaker")
    return AudioState(outputs=tuple(output(name, 50) for name in devices), default_output=default)


async def test_choose_switches_as_select_does_and_says_why_not(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = ChoiceStrip(surface.strips[0], env, ID, Direction.OUTPUT, CHOICES, Look(None, "cyan"))
    channels = {"main_output": strip}
    strip.update(sound("phones"))

    def choose(**args: object) -> tuple[bool, str | None, object]:
        reply = act(channels, Act("channel:main_output", "choose", dict(args)))
        return reply.ok, reply.code, (reply.data or {}).get("choice")

    assert choose(choice="speaker") == (True, None, "Speaker")
    await settle()
    assert backend.calls == [("set_default", Direction.OUTPUT, "speaker")]
    strip.update(sound("speaker"))
    assert channel_views(channels, {"main_output": "output"}) == (
        ChannelView(
            "main_output",
            ("Phones", "Speaker", "Buds"),
            ("Phones", "Speaker", "Buds"),
            "Speaker",
            kind="output",
            label="Speaker",
            color="cyan",
            volume=50,
            muted=False,
            devices=("speaker",),
            name="Strip 1",
            choice_devices=("phones", "speaker", "buds"),
            choice_patterns=("phones", "speaker", "buds"),
            # where its fader ends: `behavior.max_volume`
            max_volume=100,
            # the name of the choice outside the LCD, e.g. in a status bar
            long_label="Speakers",
            choice_long_labels=("", "Speakers", ""),
        ),
    )
    # a choice without a long label of its own goes by its label, not by the long label of the channel
    strip.set_look(Look(None, "cyan", long_label="Main output"))
    strip.update(sound("phones"))
    view = channel_views(channels, {"main_output": "output"})[0]
    assert (view.long_label, view.channel_long_label) == ("Phones", "Main output")
    strip.update(sound("speaker"))
    # the toggle of polybar: none of the two was the default since the start but Phones
    assert choose(step=1, only=["Phones", "Buds"]) == (True, None, "Phones")
    assert choose(choice="#2") == (True, None, "Speaker")
    await settle()
    backend.calls.clear()
    strip.update(sound("speaker"))
    # already there: nothing to do
    assert choose(choice="Speaker") == (True, None, "Speaker")
    await settle()
    assert backend.calls == []

    strip.update(sound("speaker", buds=False))
    assert choose(choice="Buds")[:2] == (False, "not_there")
    assert choose(step=1, only=["Buds"])[:2] == (False, "none_there")
    assert choose(choice="Tv")[:2] == (False, "unknown_choice")
    assert choose(step=2)[:2] == (False, "bad_args")
    assert choose()[:2] == (False, "bad_args")
    assert act(channels, Act("channel:browser", "choose", {"choice": "x"})).code == "unknown_target"
    unknown = act(channels, Act("channel:main_output", "media", {}))
    assert (unknown.code, unknown.message) == (
        "unknown_action",
        "There is no action media (choose, volume, mute, loudness, loudness_profile, value, press)",
    )


async def test_volume_and_mute_go_as_the_encoder_and_mute_do(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = ChoiceStrip(surface.strips[0], env, ID, Direction.OUTPUT, CHOICES, Look(None, "cyan"))
    channels = {"main_output": strip}
    strip.update(sound("phones"))

    def do(action: str, **args: object) -> Reply:
        return act(channels, Act("channel:main_output", action, dict(args)))

    assert do("volume", volume=30).data == {"channel": "main_output", "volume": 30}
    # the fader follows, as for the encoder
    assert surface.strips[0].fader == fader_value(0.3)
    await settle()
    assert do("volume", delta=-5).data == {"channel": "main_output", "volume": 25}
    # within the range of the fader
    assert do("volume", delta=500).data == {"channel": "main_output", "volume": 100}
    await settle()
    # only the latest of two at once, as for the fader
    assert [call for call in backend.calls if call[0] == "set_device_volume"] == [
        ("set_device_volume", Direction.OUTPUT, "phones", 30),
        ("set_device_volume", Direction.OUTPUT, "phones", 100),
    ]
    assert do("mute", toggle=True).data == {"channel": "main_output", "muted": True}
    await settle()
    assert ("set_device_mute", Direction.OUTPUT, "phones", True) in backend.calls
    assert do("mute", muted=True).message == "main_output: muted already"
    assert do("mute", muted=False).data == {"channel": "main_output", "muted": False}

    for bad in ({}, {"volume": 30, "delta": 1}, {"volume": "30"}, {"volume": True}):
        assert act(channels, Act("channel:main_output", "volume", bad)).code == "bad_args"
    assert do("mute", toggle=False).code == "bad_args"
    assert do("mute", muted="yes").code == "bad_args"
    # no loudness on an output
    assert do("loudness", toggle=True).code == "unknown_action"
    # none of the choices there: idle
    strip.update(AudioState(outputs=(output("tv", 50),), default_output="tv"))
    assert do("volume", volume=30).code == "idle"
    assert do("mute", toggle=True).code == "idle"


async def test_loudness_and_its_profile_go_as_the_buttons_do(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    filters = LoudnessFilters(Path("loudness"), backend)
    env.commands.loudness = filters
    strip = AppGroupStrip(surface.strips[0], env, ID, ("firefox",), Look("Browser", "yellow"))
    strip.loudness = "browser"
    channels = {"browser": strip}
    strip.update(AudioState(streams=(stream(7, "Firefox", "firefox", volume=40),)))

    def do(action: str, **args: object) -> Reply:
        return act(channels, Act("channel:browser", action, dict(args)))

    assert channel_views(channels, {"browser": "apps"}) == (
        ChannelView(
            "browser",
            kind="apps",
            label="Browser",
            color="yellow",
            volume=40,
            muted=False,
            streams=(7,),
            loudness=True,
            loudness_profile="music",
            name="Strip 1",
            max_volume=100,
            long_label="Browser",
        ),
    )
    assert do("loudness", toggle=True).data == {"channel": "browser", "loudness": False, "profile": "music"}
    assert not filters.is_on("browser")
    assert do("loudness", on=False).message == "browser: even loudness off already"
    assert do("loudness", on=True).data == {"channel": "browser", "loudness": True, "profile": "music"}
    # the LCD names the profile it plays with, as for the button
    assert strip.notice == "music"
    assert do("loudness_profile", step=1).data == {"channel": "browser", "profile": "movies"}
    assert do("loudness_profile", profile="speech").data == {"channel": "browser", "profile": "speech"}
    assert (filters.profile("browser"), strip.notice) == ("speech", "speech")
    assert do("loudness_profile", profile="loud").code == "bad_args"
    assert do("loudness_profile", step=-1).code == "bad_args"
    assert do("loudness", on="on").code == "bad_args"

    strip.loudness = None
    assert do("loudness", toggle=True).code == "unknown_action"
    assert channel_views(channels, {})[0].loudness is None
    strip.close()


async def test_a_custom_channel_sets_its_value_and_presses_its_buttons_as_its_strip_does(
    surface: RecordingSurface, env: StripEnv
) -> None:
    commands = ProgramCommands()
    setup = CustomStripConfig.model_validate(
        {
            "type": "custom",
            "description": "Brightness",
            "fader": {"set": "brightness {value}", "min": 0.3, "max": 1.0, "format": "{value:.0%}"},
            "meter": {"watch": "level --watch", "min": 0, "max": 1},
            "mute": {"press": {"run": "blackout"}, "led": {"watch": "black --watch"}, "label": "Black"},
        }
    )
    strip = build(setup, surface.strips[0], replace(env, commands=commands))
    assert isinstance(strip, CustomStrip)
    channels: dict[str, StripController] = {"screen": strip}

    def do(action: str, **args: object) -> Reply:
        return act(channels, Act("channel:screen", action, args))

    commands.print_to("level --watch", "0.25")
    commands.print_to("black --watch", "on")
    assert do("value", value=0.8).data == {"channel": "screen", "value": 0.8}
    await settle()
    assert commands.runs[-1] == ["brightness", "0.8"]
    # its fader follows, as for a turn of the encoder
    assert surface.strips[0].fader == fader_value((0.8 - 0.3) / 0.7)
    assert do("value", value=5).data == {"channel": "screen", "value": 1.0}
    view = channel_views(channels, {"screen": "custom"})[0]
    assert (view.value, view.value_min, view.value_max, view.value_text, view.level) == (1.0, 0.3, 1.0, "100%", 0.25)
    assert (view.value_format, view.description) == ("{value:.0%}", "Brightness")
    assert view.buttons == (ButtonView("mute", "Runs a program of your own.", "on", "Black"),)
    # the virtual device names it too
    assert strip.describe()["mute"] == "Black: Runs a program of your own."
    assert do("press", button="mute").ok
    await settle()
    assert commands.runs[-1] == ["blackout"]
    assert do("press", button="solo").code == "unknown_action"
    assert do("value", value="bright").code == "bad_args"
    assert do("volume", volume=40).code == "unknown_action"
    strip.close()
    await commands.wait_closed()
