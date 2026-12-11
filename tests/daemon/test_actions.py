"""
Actions of other programs on the channels (`live.Act`): the reply, and that they run the code of the button.
"""

from tests.support.audio import FakeBackend, output
from tests.support.hardware import RecordingSurface
from tests.support.strips import ID
from tests.support.tasks import settle
from xtouch_daemon.audio.model import AudioState, Direction
from xtouch_daemon.config.audio_strips import ChoiceConfig
from xtouch_daemon.daemon.actions import act, channel_views
from xtouch_daemon.live.messages import Act, ChannelView
from xtouch_daemon.strips.base import Look, StripEnv
from xtouch_daemon.strips.device import ChoiceStrip

CHOICES = (
    ChoiceConfig(label="Phones", device="phones"),
    ChoiceConfig(label="Speaker", device="speaker"),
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
    assert channel_views(channels) == (
        ChannelView("main_output", ("Phones", "Speaker", "Buds"), ("Phones", "Speaker", "Buds"), "Speaker"),
    )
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
    assert act(channels, Act("channel:main_output", "volume", {})).code == "unknown_action"
