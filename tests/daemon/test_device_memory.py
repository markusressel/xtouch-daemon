"""
The devices the daemon saw, kept in its state directory for the suggestions of the GUI: remembered, kept up to date,
forgotten after a while or on request, and a file that can't be read or written never stops the daemon.
"""

import json
from pathlib import Path

import pytest

from tests.support.audio import output, source
from xtouch_daemon.audio.model import AudioState, Card
from xtouch_daemon.daemon.device_memory import FORGET_AFTER, DeviceMemory
from xtouch_daemon.live.messages import KnownDevice

DAY = 24 * 3600.0


class Clock:
    def __init__(self, now: float = 1_000_000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


STATE = AudioState(
    outputs=(output("speaker", card="card0"), output("buds")),
    inputs=(source("mic"),),
    cards=(Card("card0", "analog"),),
)


def test_the_devices_seen_are_remembered_with_the_profile_of_their_card(tmp_path: Path):
    clock = Clock()
    path = tmp_path / "state" / "devices.json"
    memory = DeviceMemory(path, clock)

    assert memory.see(STATE)

    assert memory.known().devices == (
        KnownDevice("buds", "buds description", "output", None, None, clock.now, 50, False),
        KnownDevice("speaker", "speaker description", "output", "card0", "analog", clock.now, 50, False),
        KnownDevice("mic", "mic description", "input", None, None, clock.now, 80, False),
    )
    # kept for the next start, and read back
    assert len(json.loads(path.read_text())) == 3
    assert DeviceMemory(path, clock).known() == memory.known()


def test_the_volume_of_a_device_is_kept_when_it_goes_not_at_every_step(tmp_path: Path):
    clock = Clock()
    path = tmp_path / "devices.json"
    memory = DeviceMemory(path, clock)
    memory.see(STATE)

    clock.now += 60
    quieter = AudioState(outputs=(output("speaker", card="card0"), output("buds", 30, True)), cards=STATE.cards)
    assert not memory.see(quieter)  # a new volume alone isn't written
    assert memory.see(AudioState(outputs=(output("speaker", card="card0"),), cards=STATE.cards))  # the buds go

    buds = next(d for d in DeviceMemory(path, clock).known().devices if d.name == "buds")
    assert (buds.volume, buds.muted) == (30, True)


def test_a_file_from_before_the_volumes_reads_without_them(tmp_path: Path):
    path = tmp_path / "devices.json"
    entry = {"name": "buds", "description": "Buds", "direction": "output", "card": None, "profile": None, "seen": 1.0}
    path.write_text(json.dumps([entry]))

    (buds,) = DeviceMemory(path, Clock(2.0)).known().devices

    assert (buds.description, buds.volume, buds.muted) == ("Buds", None, None)


def test_a_device_not_seen_for_a_long_time_is_forgotten(tmp_path: Path):
    clock = Clock()
    path = tmp_path / "devices.json"
    memory = DeviceMemory(path, clock)
    memory.see(STATE)

    clock.now += FORGET_AFTER - DAY
    memory.see(AudioState(outputs=(output("buds"),)))
    clock.now += 2 * DAY
    # also at the start of the next daemon
    assert [device.name for device in DeviceMemory(path, clock).known().devices] == ["buds"]
    memory.see(AudioState(outputs=(output("buds"),)))
    assert [device.name for device in memory.known().devices] == ["buds"]


def test_a_device_is_forgotten_on_request(tmp_path: Path):
    clock = Clock()
    path = tmp_path / "devices.json"
    memory = DeviceMemory(path, clock)
    memory.see(STATE)

    assert memory.forget("buds", "output")
    assert not memory.forget("buds", "output")
    # by its direction: an input of that name is another device
    assert not memory.forget("speaker", "input")
    assert [device.name for device in DeviceMemory(path, clock).known().devices] == ["speaker", "mic"]


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '[{"name": "buds"}]',
        '[{"name": "a", "description": "b", "direction": "output", "card": null, '
        '"profile": null, "seen": "yesterday"}]',
    ],
)
def test_a_file_that_can_not_be_read_is_logged_and_starts_empty(
    tmp_path: Path, content: str, caplog: pytest.LogCaptureFixture
):
    path = tmp_path / "devices.json"
    path.write_text(content)

    assert DeviceMemory(path, Clock()).known().devices == ()
    assert f"Can't read the devices seen from {path}" in caplog.text
