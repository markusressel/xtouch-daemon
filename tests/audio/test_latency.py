import asyncio
import json
from typing import Any

from tests.support.processes import FakeProcess
from xtouch_daemon.audio.latency import Latencies, apply_dump, latencies_of

MS = 1_000_000
"""Nanoseconds in a millisecond, the unit of PipeWire's latencies."""


def node(id_: int, name: str, media_class: str, serial: int) -> dict[str, Any]:
    props = {"node.name": name, "media.class": media_class, "object.serial": serial}
    return {"id": id_, "type": "PipeWire:Interface:Node", "info": {"props": props}}


def port(id_: int, node_id: int, downstream_ms: int) -> dict[str, Any]:
    latency = [
        {"direction": "Input", "minNs": 0, "maxNs": downstream_ms * MS},
        {"direction": "Output", "minNs": 0, "maxNs": 7 * MS},
    ]
    return {
        "id": id_,
        "type": "PipeWire:Interface:Port",
        "info": {"props": {"node.id": node_id}, "params": {"Latency": latency}},
    }


GRAPH = [
    node(1, "bluez_output.buds", "Audio/Sink", 101),
    port(11, 1, 264),
    port(12, 1, 264),
    node(2, "Brave", "Stream/Output/Audio", 102),
    port(21, 2, 264),
    node(3, "mic", "Audio/Source", 103),
    port(31, 3, 20),
]


def test_streams_and_outputs_take_the_latency_of_their_ports_inputs_none():
    objects: dict[int, dict[str, Any]] = {}
    apply_dump(objects, GRAPH)
    # by node name and by serial (the index of a stream); the latency to the ear (Input), not back from the start
    assert latencies_of(objects) == {"bluez_output.buds": 0.264, "101": 0.264, "Brave": 0.264, "102": 0.264}
    # a removed node takes its latency with it
    apply_dump(objects, [{"id": 2, "info": None}])
    assert "102" not in latencies_of(objects)


async def test_follows_the_graph_with_pw_dump():
    process = FakeProcess()
    commands: list[tuple[str, ...]] = []

    async def spawn(*command: str, **kwargs: Any) -> FakeProcess:
        commands.append(command)
        return process

    latencies = Latencies(spawn)
    changes: list[float] = []
    task = asyncio.create_task(latencies.follow(lambda: changes.append(latencies.of("102"))))
    # pw-dump writes an array at a time, its objects indented, its end at the start of a line
    process.stdout.feed_data(json.dumps(GRAPH, indent=2).encode() + b"\n")
    process.stdout.feed_data(json.dumps([port(21, 2, 40)], indent=2).encode() + b"\n")
    await asyncio.sleep(0)
    assert changes == [0.264, 0.04]
    assert commands[0][-3:] == ("pw-dump", "--monitor", "--no-colors")
    assert latencies.of(None) == 0.0
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    # without pw-dump the meters don't wait
    assert latencies.of("102") == 0.0
