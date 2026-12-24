"""Boosts: a `pipewire` per boosted device, its gain set by `pw-cli`, the volume handed over at its start and end."""

import asyncio
import json
import logging
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from tests.support.audio import FakeBackend, output, source
from xtouch_daemon.audio import filters as filters_module
from xtouch_daemon.audio.boost import Boosts, Wanted, filter_config, matching, node_name, wanted
from xtouch_daemon.audio.model import AudioState, Boost, Direction
from xtouch_daemon.config.boost import BoostConfig

pytestmark = pytest.mark.looptime(False)

SPEAKER = "alsa_output.pci-0000_11_00.4.iec958-stereo"
OUT = (Direction.OUTPUT, SPEAKER)
STEREO = ("front-left", "front-right")


def script(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def bin(tmp_path: Path) -> Path:
    """A `pipewire` that logs how it was started and runs until killed, a `pw-cli` that logs its arguments."""
    script(tmp_path / "pipewire", f'echo "$@" >> {tmp_path}/pipewire.log; exec sleep 60')
    script(tmp_path / "pw-cli", f'for a in "$@"; do echo "$a"; done >> {tmp_path}/pw-cli.log')
    return tmp_path


def boosts(bin: Path, backend: FakeBackend, installed: bool = True) -> Boosts:
    return Boosts(bin / "run", backend, str(bin / "pipewire"), str(bin / "pw-cli"), installed=lambda: installed)


async def until(condition: object) -> None:
    for _ in range(500):
        if condition():  # type: ignore[operator]
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the condition did not come true")


def module_args(config: str) -> dict[str, object]:
    modules = json.loads(config.split("context.modules = ", 1)[1])
    return modules[-1]["args"]


def test_the_filter_of_an_output_and_of_an_input() -> None:
    args = module_args(filter_config(Direction.OUTPUT, SPEAKER, Wanted(10.0, "Speaker")))
    graph = args["filter.graph"]
    assert isinstance(graph, dict)
    # the gain as a factor per channel, then the stereo Compressor as a limiter at -1 dBFS on the louder channel
    assert [node["control"]["Mult"] for node in graph["nodes"][:2]] == [pytest.approx(10**0.5)] * 2
    assert graph["nodes"][2]["plugin"].endswith("compressor_stereo")
    assert graph["nodes"][2]["control"]["scs"] == 5
    assert graph["nodes"][2]["control"]["al"] == pytest.approx(0.891251, abs=1e-6)
    assert args["audio.position"] == ["FL", "FR"]
    sink, stream = args["capture.props"], args["playback.props"]
    assert sink == {
        "node.name": node_name(SPEAKER),
        "node.description": "Speaker",
        "media.class": "Audio/Sink",
        "xtouch.boost": SPEAKER,
        "xtouch.boost.db": "10.0",
        "node.passive": True,
        "session.suspend-timeout-seconds": 0,
    }
    # it waits for the output while its card is in another profile, and never plays to another one
    assert stream == {
        "node.name": f"{node_name(SPEAKER)}_out",
        "target.object": SPEAKER,
        "node.dont-fallback": True,
        "node.linger": True,
        "stream.dont-remix": True,
        "xtouch.boost": SPEAKER,
        "session.suspend-timeout-seconds": 0,
    }

    # a mono microphone: the mono Compressor, the source is the playback side, the microphone sleeps meanwhile
    args = module_args(filter_config(Direction.INPUT, "mic", Wanted(6.0, "Mic", ("mono",))))
    graph = args["filter.graph"]
    assert isinstance(graph, dict)
    assert graph["inputs"] == ["gain:In"]
    assert graph["nodes"][1]["plugin"].endswith("compressor_mono")
    assert "scs" not in graph["nodes"][1]["control"]
    assert args["playback.props"]["media.class"] == "Audio/Source"  # type: ignore[index]
    assert args["capture.props"]["node.passive"] is True  # type: ignore[index]
    assert args["capture.props"]["target.object"] == "mic"  # type: ignore[index]


def test_a_node_name_wins_over_wildcards_else_the_first_key() -> None:
    keys = {"bluez_output.*": 3.0, "Buds": 5.0, "bluez_output.buds": 8.0}
    assert matching(keys, "bluez_output.buds", "Buds") == ["bluez_output.buds", "bluez_output.*", "Buds"]
    assert matching(keys, "bluez_output.other", "Other") == ["bluez_output.*"]


def test_the_boosts_the_configuration_wants(caplog: pytest.LogCaptureFixture) -> None:
    config = BoostConfig(outputs={"bluez_output.*": 3.0, "bluez_output.quiet": 0.0, SPEAKER: 10.0}, inputs={"mic": 6})
    surround = replace(output("bluez_output.surround"), positions=("front-left", "front-right", "lfe"))
    state = AudioState(
        outputs=(
            replace(output(SPEAKER), positions=STEREO),
            replace(output("bluez_output.buds"), positions=STEREO),
            replace(output("bluez_output.quiet"), positions=STEREO),
            surround,
        ),
        inputs=(replace(source("mic"), positions=("mono",)),),
    )
    warned: set[tuple[Direction, str]] = set()
    with caplog.at_level(logging.WARNING):
        found = wanted(config, state, {}, warned)
    # 0 is none; a surround output gets none, with a warning
    assert found == {
        OUT: Wanted(10.0, f"{SPEAKER} description"),
        (Direction.OUTPUT, "bluez_output.buds"): Wanted(3.0, "bluez_output.buds description"),
        (Direction.INPUT, "mic"): Wanted(6.0, "mic description", ("mono",)),
    }
    assert "only for mono and stereo" in caplog.text
    # the card in another profile: the output is gone, its boost stays, and takes a new value
    config = BoostConfig(outputs={SPEAKER: 12.0})
    assert wanted(config, AudioState(), found, warned) == {OUT: Wanted(12.0, f"{SPEAKER} description")}


def boosted(volume: int = 100, muted: bool = False, default: bool = False, streams: tuple[int, ...] = ()) -> AudioState:
    """The output with its boost running, the boost at 50 %."""
    device = replace(output(SPEAKER, volume=50), boost=10.0, boost_node=node_name(SPEAKER), fraction=0.5)
    boost = Boost(Direction.OUTPUT, SPEAKER, node_name(SPEAKER), volume, muted, default, streams, (7,))
    return AudioState(outputs=(device,), boosts=(boost,), default_output=SPEAKER)


async def test_a_boost_takes_the_volume_holds_the_output_and_gives_it_back(
    bin: Path, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    # (the state here never tells that the streams left: no waiting for it)
    monkeypatch.setattr(filters_module, "LEAVE_TIMEOUT", 0.0)
    monkeypatch.setattr(filters_module, "LEAVE_SETTLE", 0.0)
    filters = boosts(bin, backend)
    filters.want({OUT: Wanted(10.0, "Speaker")})
    await until(lambda: (bin / "pipewire.log").exists())
    config = bin / "run" / f"{node_name(SPEAKER)}.conf"
    assert (bin / "pipewire.log").read_text().split() == ["-c", str(config)]

    # its sink came, the output itself at 150 % and muted: 150 % sounds like 102 % with 10 dB (the volume is cubic),
    # the boost takes it; holding the output at 100 % is `audio.reconcile`'s, once the boost settled
    settled: list[bool] = []
    filters.on_settled = lambda: settled.append(True)
    filters.update(boosted(volume=150, muted=True, default=True, streams=(5,)))
    assert filters.settled() == frozenset()
    await until(lambda: settled)
    assert backend.calls == [
        ("set_device_volume", Direction.OUTPUT, SPEAKER, 102),
        ("set_device_mute", Direction.OUTPUT, SPEAKER, True),
    ]
    assert filters.settled() == {OUT}
    # only once
    backend.calls.clear()
    filters.update(boosted(volume=40))
    await asyncio.sleep(0.05)
    assert backend.calls == []

    # another value: the gain of the running filter, no restart
    filters.want({OUT: Wanted(6.0, "Speaker")})
    await until(lambda: (bin / "pw-cli.log").exists() and "gain_r" in (bin / "pw-cli.log").read_text())
    params = (bin / "pw-cli.log").read_text().splitlines()
    assert params[:3] == ["set-param", node_name(SPEAKER), "Props"]
    assert params[3].startswith('{ params = [ "gain_l:Mult" 1.99')
    # its file holds it once it was set (the next daemon adopts by it)
    await until(lambda: '"xtouch.boost.db": "6.0"' in config.read_text())
    assert len((bin / "pipewire.log").read_text().splitlines()) == 1

    # its end: the boost at 50 % with 6 dB is the output at 63 %, the output itself is the default as the boost was,
    # the stream on the boost goes back, then the filter ends
    backend.calls.clear()
    filters.update(boosted())
    await filters.close()
    assert backend.calls == [
        ("set_device_volume", Direction.OUTPUT, SPEAKER, 63, "raw"),
        ("set_default", Direction.OUTPUT, SPEAKER, "raw"),
        ("move_stream", 7, SPEAKER, "raw"),
    ]
    assert not filters.runs(*OUT)
    assert not config.exists()


async def test_a_boost_never_plays_louder_for_a_moment_at_its_start_or_end(
    bin: Path, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filters_module, "LEAVE_TIMEOUT", 0.0)
    monkeypatch.setattr(filters_module, "LEAVE_SETTLE", 0.0)
    filters = boosts(bin, backend)
    # the output at 150 % before its boost: streams that WirePlumber moves to the new boost at once would play
    # through it into 150 %, so the output goes to 100 % first
    # it starts before the first state, as at the start of the daemon
    filters.want({OUT: Wanted(10.0, "Speaker")})
    filters.update(AudioState(outputs=(output(SPEAKER, volume=150),), default_output=SPEAKER))
    await until(lambda: backend.calls)
    assert backend.calls == [("set_device_volume", Direction.OUTPUT, SPEAKER, 100, "raw")]
    # the boost takes the 150 % it had: 102 % with 10 dB
    filters.update(boosted(volume=100))
    await until(lambda: len(backend.calls) == 2)
    assert backend.calls[1] == ("set_device_volume", Direction.OUTPUT, SPEAKER, 102)

    # its end at 90 % is 132 % without it: the default and the stream go to the output at 100 % first (quieter),
    # then the volume, once the stream left the boost (the sound server takes a move before it links the stream)
    monkeypatch.setattr(filters_module, "LEAVE_TIMEOUT", 5.0)
    backend.calls.clear()
    state = boosted()
    state = replace(state, outputs=(replace(state.outputs[0], volume=90, fraction=0.9),))
    filters.update(state)
    closing = asyncio.create_task(filters.close())
    await until(lambda: ("move_stream", 7, SPEAKER, "raw") in backend.calls)
    await asyncio.sleep(0.1)
    assert backend.calls[-1] == ("move_stream", 7, SPEAKER, "raw")
    filters.update(replace(state, boosts=(replace(state.boosts[0], boosted=()),)))
    await closing
    assert backend.calls == [
        ("set_default", Direction.OUTPUT, SPEAKER, "raw"),
        ("move_stream", 7, SPEAKER, "raw"),
        ("set_device_volume", Direction.OUTPUT, SPEAKER, 132, "raw"),
    ]


async def test_a_stream_that_does_not_leave_the_boost_is_waited_for_once(
    bin: Path, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filters_module, "LEAVE_TIMEOUT", 0.3)
    monkeypatch.setattr(filters_module, "LEAVE_SETTLE", 0.0)
    filters = boosts(bin, backend)
    filters.want({OUT: Wanted(10.0, "Speaker")})
    await until(lambda: (bin / "pipewire.log").exists())
    state = boosted()
    # its end at 90 %, and the state keeps showing the stream on the boost
    filters.update(replace(state, outputs=(replace(state.outputs[0], volume=90, fraction=0.9),)))
    waits: list[None] = []
    until_left = filters._until_left

    async def counted(key: tuple[Direction, str]) -> bool:
        waits.append(None)
        return await until_left(key)

    monkeypatch.setattr(filters, "_until_left", counted)
    await filters.close()
    # the volume after the wait, and no second wait
    assert backend.calls[-1] == ("set_device_volume", Direction.OUTPUT, SPEAKER, 132, "raw")
    assert len(waits) == 1


async def test_without_the_plugin_no_boost_runs(
    bin: Path, backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    filters = boosts(bin, backend, installed=False)
    with caplog.at_level(logging.WARNING):
        filters.want({OUT: Wanted(10.0, "Speaker")})
    assert not filters.runs(*OUT)
    assert "lsp-plugins-lv2" in caplog.text
    await filters.close()
