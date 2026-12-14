"""The pins of streams in PipeWire's metadata: read from `pw-metadata -m`, written with `pw-metadata`, against fakes."""

import asyncio
from typing import Any

import pytest

from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.model import AudioState, Capture, Device, Direction, Stream
from xtouch_daemon.audio.pins import (
    PinningBackend,
    Pins,
    Update,
    apply_update,
    parse_update,
    pinned_nodes,
    with_pins,
)
from xtouch_daemon.system.processes import dies_with_parent


class FakeProcess:
    def __init__(self, code: int = 0) -> None:
        self.stdout = asyncio.StreamReader()
        self.returncode: int | None = None
        self._code = code

    async def wait(self) -> int:
        self.returncode = self._code
        return self._code

    def kill(self) -> None:
        self.stdout.feed_eof()


class FakeSpawn:
    """Starts no process: records the commands, gives fake processes (the monitor first, if any)."""

    def __init__(self, code: int = 0, missing: bool = False) -> None:
        self.commands: list[tuple[str, ...]] = []
        self.monitor = FakeProcess()
        self._code = code
        self._missing = missing

    async def __call__(self, *command: str, **kwargs: Any) -> FakeProcess:
        if self._missing:
            raise FileNotFoundError(command[0])
        self.commands.append(command)
        return self.monitor if "-m" in command else FakeProcess(self._code)


def test_a_line_of_pw_metadata_is_an_update_of_a_key():
    assert parse_update("update: id:216 key:'target.object' value:'19989' type:'Spa:Id'") == Update(
        216, "target.object", "19989"
    )
    assert parse_update(
        "update: id:0 key:'default.audio.sink' value:'{\"name\":\"x\"}' type:'Spa:String:JSON'"
    ) == Update(0, "default.audio.sink", '{"name":"x"}')
    assert parse_update("update: id:216 key:'target.node' value:'(null)' type:'(null)'") == Update(
        216, "target.node", None
    )
    assert parse_update("update: id:216 key:'(null)' value:'(null)' type:'(null)'") == Update(216, None, None)
    assert parse_update('Found "default" metadata 56') is None


def test_a_node_is_pinned_while_a_key_names_a_target():
    keys: dict[int, dict[str, str]] = {}
    for update in (
        Update(216, "target.object", "19989"),
        Update(216, "target.node", "137"),
        Update(330, "target.object", "-1"),
        Update(330, "target.node", "-1"),
        Update(0, "default.audio.sink", "{}"),
    ):
        apply_update(keys, update)
    assert pinned_nodes(keys) == {216}

    # unpinned, or its keys gone
    apply_update(keys, Update(216, "target.object", "-1"))
    apply_update(keys, Update(216, "target.node", "-1"))
    apply_update(keys, Update(330, None, None))
    assert pinned_nodes(keys) == frozenset()
    assert 330 not in keys


def test_the_state_tells_what_is_pinned_and_nothing_while_the_pins_are_unknown():
    state = AudioState(
        streams=(Stream(1, "Firefox", "firefox", 50, False, False, node=10), Stream(2, "mpv", "mpv", 50, False, False)),
        captures=(Capture(3, "Discord", "Discord", "mic", Direction.INPUT, False, node=11),),
    )

    pinned = with_pins(state, frozenset({10, 11}))
    assert [s.pinned for s in pinned.streams] == [True, False]
    assert pinned.captures[0].pinned
    assert [s.pinned for s in with_pins(state, None).streams] == [None, None]


async def test_pins_follow_the_metadata_and_are_unknown_once_pw_metadata_ends():
    spawn = FakeSpawn()
    pins = Pins(spawn)
    changes: list[frozenset[int] | None] = []
    task = asyncio.create_task(pins.follow(lambda: changes.append(pins.pinned)))
    await asyncio.sleep(0)
    assert pins.pinned is None

    spawn.monitor.stdout.feed_data(
        b'Found "default" metadata 56\n'
        b"update: id:216 key:'target.object' value:'19989' type:'Spa:Id'\n"
        b"update: id:216 key:'target.node' value:'137' type:'Spa:Id'\n"
    )
    await asyncio.sleep(0.01)
    assert changes == [frozenset(), frozenset({216})]
    assert spawn.commands == [tuple(dies_with_parent(["pw-metadata", "-m", "-n", "default"]))]

    spawn.monitor.stdout.feed_eof()
    await asyncio.sleep(0.01)
    assert pins.pinned is None
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_without_pw_metadata_the_pins_stay_unknown():
    pins = Pins(FakeSpawn(missing=True))
    await pins.follow(lambda: None)  # returns at once
    assert pins.pinned is None


async def test_a_pin_names_the_serial_and_the_node_of_the_target_and_unpinning_sets_both_to_minus_one():
    spawn = FakeSpawn()
    pins = Pins(spawn)

    await pins.pin(216, 19989, 137)
    await pins.unpin(216)

    assert spawn.commands == [
        ("pw-metadata", "-n", "default", "216", "target.object", "19989", "Spa:Id"),
        ("pw-metadata", "-n", "default", "216", "target.node", "137", "Spa:Id"),
        ("pw-metadata", "-n", "default", "216", "target.object", "-1", "Spa:Id"),
        ("pw-metadata", "-n", "default", "216", "target.node", "-1", "Spa:Id"),
    ]
    with pytest.raises(AudioCommandError):
        await Pins(FakeSpawn(code=1)).unpin(216)


async def test_a_move_of_the_mixer_pins_even_to_the_default_output():
    spawn = FakeSpawn()
    pins = Pins(spawn)
    pins.available = True
    backend = PinningBackend(pins=pins)
    backend._came(  # pyright: ignore[reportPrivateUsage]
        AudioState(
            outputs=(Device("phones", "Phones", Direction.OUTPUT, 50, False, True, serial=41, node=12),),
            streams=(Stream(1, "Firefox", "firefox", 50, False, False, sink="phones", node=10),),
            default_output="phones",
        )
    )

    await backend.move_stream(1, "phones")
    await backend.follow_default_stream(1)

    assert [command[3:6] for command in spawn.commands] == [
        ("10", "target.object", "41"),
        ("10", "target.node", "12"),
        ("10", "target.object", "-1"),
        ("10", "target.node", "-1"),
    ]
