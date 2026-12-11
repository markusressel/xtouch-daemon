import asyncio
from collections.abc import Callable
from typing import Any

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.model import AudioState, Card, Device, Direction, Port, Profile, Stream
from xtouch_daemon.gui.domain.mixer import Change, Coalescer, Control, Tab, mixer_rows, write_of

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
            (Port("headphones", "Headphones", True), Port("lineout", "Line Out", False)),
            "headphones",
        ),
        Device(BUDS, "Buds", Direction.OUTPUT, 40, True, False, None, None, None, (Port("only", "Only"),), "only"),
    ),
    streams=(Stream(7, "Firefox", "firefox", 72, False, False, 0.0, sink=BUDS, media="YouTube"),),
    cards=(Card("onboard", "analog", (Profile("analog", "Analog"), Profile("hdmi", "HDMI", available=False))),),
    default_output=PHONES,
)


def rows(tab: Tab) -> dict[str, dict[str, Any]]:
    return dict(mixer_rows(AUDIO, tab))


def test_a_stream_shows_where_it_plays_and_can_move_to_every_output():
    row = rows(Tab.PLAYBACK)["s:7"]

    assert (row["title"], row["detail"], row["volume"]) == ("Firefox", "YouTube", 72)
    assert [target["value"] for target in row["targets"]] == [PHONES, BUDS]
    assert row["target"] == 1


def test_an_output_has_its_default_ports_and_the_profiles_of_its_card():
    outputs = rows(Tab.OUTPUTS)
    phones, buds = outputs[f"o:{PHONES}"], outputs[f"o:{BUDS}"]

    assert (phones["isDefault"], buds["isDefault"]) == (True, False)
    assert phones["detail"] == ""
    assert buds["detail"] == "Plays: Firefox"
    assert [p["text"] for p in phones["ports"]] == ["Headphones", "Line Out (unplugged)"]
    assert phones["port"] == 0
    # one port is no choice, and a device without a card has no profiles
    assert (buds["ports"], buds["profiles"]) == ([], [])
    assert [p["text"] for p in phones["profiles"]] == ["Analog", "HDMI (unavailable)"]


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
