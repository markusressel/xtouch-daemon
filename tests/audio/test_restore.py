"""When a new stream has its volume: `pw-dump` of its node, against a fake."""

import asyncio
import json
from typing import Any

from tests.support.audio import stream
from tests.support.processes import FakeProcess
from tests.support.tasks import settle
from xtouch_daemon.audio.model import Stream
from xtouch_daemon.audio.restore import FALLBACK, Restores, node_volumes


def dump(node: int, volumes: list[float] | None, serial: int = 9) -> bytes:
    """What `pw-dump -m` prints for the node: with its channel volumes, or that it is gone (None)."""
    if volumes is None:
        return json.dumps([{"id": node, "info": None}]).encode()
    info = {"props": {"object.serial": serial}, "params": {"Props": [{"volume": 1.0}, {"channelVolumes": volumes}]}}
    return json.dumps([{"id": node, "type": "PipeWire:Interface:Node", "info": info}], indent=2).encode()


class FakeDump:
    def __init__(self, missing: bool = False) -> None:
        self.processes: dict[int, FakeProcess] = {}
        self.missing = missing

    async def __call__(self, *command: str, **kwargs: Any) -> FakeProcess:
        if self.missing:
            raise FileNotFoundError(command[0])
        process = FakeProcess()
        self.processes[int(command[-1])] = process
        return process


def game(index: int = 1, volume: int = 0, node: int = 50) -> Stream:
    s = stream(index, "Game", "game.exe", volume=volume)
    return Stream(**{**s.__dict__, "node": node, "serial": 9})


async def test_the_channel_volumes_of_the_node_come_as_pw_dump_prints_them() -> None:
    reader = asyncio.StreamReader()
    text = dump(50, []) + b"\n" + dump(51, [1.0]) + b"\n" + dump(50, [0.0, 0.0])
    # in pieces that end in the middle of an array
    for start in range(0, len(text), 40):
        reader.feed_data(text[start : start + 40])
    reader.feed_data(dump(50, [0.5], serial=10))
    reader.feed_eof()

    # the node of another serial took the id: the end
    assert [v async for v in node_volumes(reader, 50, 9)] == [(), (0.0, 0.0)]

    reader = asyncio.StreamReader()
    reader.feed_data(dump(50, None) + dump(50, [1.0]))
    reader.feed_eof()
    assert [v async for v in node_volumes(reader, 50, 9)] == []


async def test_a_new_stream_at_0_waits_until_pipewire_shows_its_node_at_0() -> None:
    spawn = FakeDump()
    restores = Restores(spawn)
    woken: list[bool] = []
    restores.changed = lambda: woken.append(True)

    marked, due = restores.mark((game(),), 0.0)
    assert [s.ready for s in marked] == [False]
    assert due == FALLBACK
    await settle()

    # not restored yet, then restored to 0 (saved at 0)
    spawn.processes[50].stdout.feed_data(dump(50, []))
    await settle()
    assert woken == []
    spawn.processes[50].stdout.feed_data(dump(50, [0.0, 0.0]))
    await settle()
    assert woken == [True]
    assert spawn.processes[50].returncode is not None
    marked, due = restores.mark((game(),), 0.01)
    assert [s.ready for s in marked] == [True]
    assert due is None
    await restores.close()


async def test_a_volume_restored_above_0_waits_for_the_sound_server_to_show_it() -> None:
    spawn = FakeDump()
    restores = Restores(spawn)
    restores.mark((game(),), 0.0)
    await settle()
    spawn.processes[50].stdout.feed_data(dump(50, [0.125, 0.125]))
    await settle()

    # pipewire-pulse still shows 0: it waits
    assert [s.ready for s in restores.mark((game(),), 0.01)[0]] == [False]
    assert [s.ready for s in restores.mark((game(volume=50),), 0.02)[0]] == [True]
    # turned down to 0 later: it stays ready
    assert [s.ready for s in restores.mark((game(volume=0),), 0.03)[0]] == [True]
    await restores.close()


async def test_without_pw_dump_a_stream_at_0_counts_as_it_is_after_the_fallback() -> None:
    restores = Restores(FakeDump(missing=True))
    assert [s.ready for s in restores.mark((game(),), 0.0)[0]] == [False]
    await settle()
    assert [s.ready for s in restores.mark((game(),), FALLBACK / 2)[0]] == [False]
    assert [s.ready for s in restores.mark((game(),), FALLBACK)[0]] == [True]
    await restores.close()


async def test_a_stream_that_goes_ends_its_pw_dump() -> None:
    spawn = FakeDump()
    restores = Restores(spawn)
    restores.mark((game(),), 0.0)
    await settle()
    restores.mark((), 0.01)
    await settle()
    assert spawn.processes[50].returncode is not None
    await restores.close()
