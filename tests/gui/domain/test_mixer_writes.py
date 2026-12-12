import asyncio
from collections.abc import Callable
from typing import Any

import pytest

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.model import AudioState, Card, Device, Direction, Profile
from xtouch_daemon.gui.domain.mixer_writes import FOLLOW_DEFAULT, Change, Coalescer, Control, act_of, write_of
from xtouch_daemon.live.messages import Act

PHONES = "alsa_output.pci.analog-stereo"
BUDS = "bluez_output.buds"
AUDIO = AudioState(
    outputs=(
        Device(
            PHONES,
            "Phones",
            Direction.OUTPUT,
            64,
            False,
            True,
            "onboard",
            0.0,
            None,
        ),
        Device(BUDS, "Buds", Direction.OUTPUT, 40, True, False),
    ),
    cards=(Card("onboard", "analog", (Profile("analog", "Analog"), Profile("hdmi", "HDMI", available=False))),),
    default_output=PHONES,
)


class Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __getattr__(self, name: str) -> Callable[..., Any]:
        async def call(*args: Any) -> None:
            self.calls.append((name, args))
            await asyncio.sleep(0.1)
            if args and args[-1] == "broken":
                raise AudioCommandError("broken")

        return call


async def run(change: Change) -> list[tuple[str, tuple[Any, ...]]]:
    write = write_of(change, AUDIO)
    assert write is not None
    backend = Recorder()
    await write(backend)  # pyright: ignore[reportArgumentType]
    return backend.calls


@pytest.mark.parametrize(
    ("change", "call"),
    [
        (Change("s:7", Control.VOLUME, 40), ("set_stream_volume", (7, 40))),
        (Change("s:7", Control.MUTE, True), ("set_stream_mute", (7, True))),
        (Change("s:7", Control.BALANCE, -0.5), ("set_stream_balance", (7, -0.5))),
        (Change("r:3", Control.VOLUME, 90), ("set_capture_volume", (3, 90))),
        (Change("r:3", Control.TARGET, "mic"), ("move_capture", (3, "mic"))),
        (Change(f"o:{PHONES}", Control.VOLUME, 64), ("set_device_volume", (Direction.OUTPUT, PHONES, 64))),
        (Change("i:mic", Control.MUTE, True), ("set_device_mute", (Direction.INPUT, "mic", True))),
        (Change(f"o:{PHONES}", Control.BALANCE, 0.25), ("set_device_balance", (Direction.OUTPUT, PHONES, 0.25))),
        (Change(f"o:{PHONES}", Control.PORT, "hp"), ("set_device_port", (Direction.OUTPUT, PHONES, "hp"))),
        (Change("k:onboard", Control.PROFILE, "hdmi"), ("set_card_profile", ("onboard", "hdmi"))),
        # the entry "Default": it follows the default output, or input
        (Change("s:7", Control.TARGET, FOLLOW_DEFAULT), ("follow_default_stream", (7,))),
        (Change("r:3", Control.TARGET, FOLLOW_DEFAULT), ("follow_default_capture", (3,))),
        (Change("s:7", Control.CHANNELS, [0.5, 0.4]), ("set_stream_channels", (7, (0.5, 0.4)))),
        (
            Change(f"o:{PHONES}", Control.CHANNELS, (1.0, 0.8)),
            ("set_device_channels", (Direction.OUTPUT, PHONES, (1.0, 0.8))),
        ),
    ],
)
async def test_each_control_of_each_row_reaches_its_command(change: Change, call: tuple[str, tuple[Any, ...]]):
    assert await run(change) == [call]


def test_a_control_a_row_doesnt_have_writes_nothing():
    assert write_of(Change("o:x", Control.CHOOSE, "a"), AUDIO) is None
    assert write_of(Change("c:main", Control.VOLUME, 3), AUDIO) is None
    assert act_of(Change("c:main", Control.BALANCE, 0.5)) is None


async def test_changes_reach_the_backend_with_the_right_target():
    assert await run(Change("s:7", Control.TARGET, PHONES)) == [("move_stream", (7, PHONES))]
    assert await run(Change("r:3", Control.MUTE, True)) == [("set_capture_mute", (3, True))]
    assert await run(Change("i:mic", Control.DEFAULT)) == [("set_default", (Direction.INPUT, "mic"))]
    # the profile of an output is the one of its card
    assert await run(Change(f"o:{PHONES}", Control.PROFILE, "hdmi")) == [("set_card_profile", ("onboard", "hdmi"))]
    assert write_of(Change(f"o:{BUDS}", Control.PROFILE, "x"), AUDIO) is None
    assert write_of(Change("k:onboard", Control.VOLUME, 3), AUDIO) is None


async def test_a_slider_sends_only_the_latest_value_once_the_running_command_finished():
    backend = Recorder()
    failures: list[str] = []
    writes = Coalescer(backend, failures.append)  # pyright: ignore[reportArgumentType]

    writes.submit("s:7/volume", lambda b: b.set_stream_volume(7, 10))
    await asyncio.sleep(0.05)  # it runs
    for percent in (20, 30, 40):
        writes.submit("s:7/volume", lambda b, p=percent: b.set_stream_volume(7, p))
    writes.submit("k:onboard/profile", lambda b: b.set_card_profile("onboard", "broken"))
    await asyncio.sleep(1)

    volumes = [args[1] for name, args in backend.calls if name == "set_stream_volume"]
    assert volumes == [10, 40]
    assert failures == ["broken"]
    await writes.close()


def test_a_change_of_a_channel_goes_to_the_daemon_as_its_button_does():
    assert act_of(Change("c:main", Control.CHOOSE, "Speaker")) == Act("channel:main", "choose", {"choice": "Speaker"})
    assert act_of(Change("c:browser", Control.LOUDNESS, False)) == Act("channel:browser", "loudness", {"on": False})
    assert act_of(Change("c:browser", Control.VOLUME, 40)) == Act("channel:browser", "volume", {"volume": 40})
    # the sound server's own strips go straight to it
    assert act_of(Change("s:7", Control.VOLUME, 40)) is None
