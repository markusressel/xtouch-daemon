from collections.abc import Sequence

import pytest

from tests.support.tasks import settle
from xtouch_daemon.audio.default_volume import DefaultVolume
from xtouch_daemon.system.commands import CommandError
from xtouch_daemon.system.tasks import Tasks


class Wpctl:
    def __init__(self) -> None:
        self.runs: list[list[str]] = []
        self.fails = False

    async def __call__(self, argv: Sequence[str]) -> None:
        self.runs.append(list(argv))
        if self.fails:
            raise CommandError("wpctl failed (1)")


async def test_sets_and_saves_the_linear_volume_once_per_change() -> None:
    wpctl = Wpctl()
    default = DefaultVolume(Tasks(), wpctl)

    default.want(None)
    default.want(50)
    default.want(50)
    await settle()

    # 50 % on PulseAudio's scale is 0.125 in WirePlumber's linear one
    assert wpctl.runs == [["wpctl", "settings", "--save", "node.stream.default-playback-volume", "0.125000"]]


async def test_a_failure_is_logged_and_tried_again_with_the_next_configuration(
    caplog: pytest.LogCaptureFixture,
) -> None:
    wpctl = Wpctl()
    wpctl.fails = True
    default = DefaultVolume(Tasks(), wpctl)

    default.want(80)
    await settle()
    assert "Can't set the volume of new applications to 80%" in caplog.text

    wpctl.fails = False
    default.want(80)
    await settle()
    assert len(wpctl.runs) == 2
