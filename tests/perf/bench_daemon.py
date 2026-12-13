"""
What the daemon costs: the time to start, and the work of each event (a tick of the meters, a new state of the sound
server, a mode, a reload), counted in calls, MIDI messages and runs of the slot resolver. Not a test (its name doesn't
start with `test_`, so the suite leaves it out): `just bench` runs it and prints its `BENCH` lines as a table. It runs
the daemon with the fakes of the tests (no device, no sound server, nothing of the machine), in real time.

The counts are exact and the same on every machine; the times vary with the machine and its load (each is the median
of several runs), so they are only reported, never checked.
"""

import asyncio
import cProfile
import os
import pstats
import statistics
import time
from collections.abc import Callable, Coroutine, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from tests.support.audio import FakeBackend, output, source, stream
from tests.support.daemon import QUIET
from tests.support.hardware import RecordingSurface
from tests.support.pulse import FakePulse, sink_input
from tests.support.waiting import until
from xtouch_daemon.audio import meter as meter_module
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.audio.pulse import PulseBackend
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.daemon import lifecycle as lifecycle_module
from xtouch_daemon.daemon.desk import METER_INTERVAL
from xtouch_daemon.daemon.lifecycle import Daemon
from xtouch_daemon.daemon.slots import BATCH
from xtouch_daemon.live.codec import decode_message, encode, encode_request
from xtouch_daemon.live.messages import (
    MetersChanged,
    PartChanged,
    SetMode,
    Snapshot,
    StreamSnapshot,
    StripChanged,
)
from xtouch_daemon.live.stream import Follower
from xtouch_daemon.slots import holds as holds_module
from xtouch_daemon.slots import simulation as simulation_module

CONFIG = """
[channel.main_output]
type = "output"
label = "Main"

[channel.mic]
type = "input"

[channel.browser]
type = "apps"
match = ["@browsers"]
label = "Browser"

[state.gaming]
mode = true
processes = ["@steam-games"]

[slots]
1 = "main_output"
2 = "browser"
3 = "people"
4 = "apps"
5 = ["mic if gaming", "apps"]
6 = "apps"
8 = "mic"
"""
"""Like a desk of every day: an output, an input, a browser, the pools of applications and people, and a mode."""

PROFILE = os.environ.get("BENCH_PROFILE")
"""`BENCH_PROFILE=meter` (or `step`): prints where the time of those events goes (cProfile)."""

RUNS = 5
"""Runs of each timed measure: the median is reported."""
TICKS = 200
"""Ticks of the meters measured."""


def report(name: str, value: float, unit: str) -> None:
    print(f"\nBENCH {name}\t{value:.3f}\t{unit}")


def audio(volume: int = 60, speaker: int = 50) -> AudioState:
    """
    The sound server with an output, an input, a browser and seven other applications; `volume` is App1's, `speaker`
    the output's.
    """
    return AudioState(
        outputs=(output("speaker", speaker),),
        inputs=(source("mic"),),
        default_output="speaker",
        default_input="mic",
        streams=(
            stream(20, "Brave", "brave"),
            *(stream(i, app=f"App{i}", binary=f"app{i}", volume=volume if i == 1 else 60) for i in range(1, 8)),
        ),
    )


class Counts:
    """What the daemon did: resolver runs, live view snapshots, MIDI messages, commands to the sound server."""

    def __init__(self, daemon: Daemon, surface: RecordingSurface, backend: FakeBackend) -> None:
        self.daemon, self.surface, self.backend = daemon, surface, backend
        self.resolves = 0
        self.snapshots = 0
        self.strips = 0
        self.captures = 0

    def mark(self) -> tuple[int, int, int, int, int]:
        return self.resolves, self.snapshots, len(self.surface.sent), len(self.backend.calls), self.captures

    def since(self, mark: tuple[int, int, int, int, int]) -> dict[str, int]:
        now = self.mark()
        names = ("resolver runs", "snapshots", "MIDI messages", "sound server commands", "meter captures")
        return {name: after - before for name, after, before in zip(names, now, mark, strict=True)}


@contextmanager
def counted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, socket_dir: Path) -> Iterator[Counts]:
    path = tmp_path / "config.toml"
    path.write_text(CONFIG)
    surface, backend = RecordingSurface(), FakeBackend()
    monkeypatch.setattr(lifecycle_module.systemd, "notify", lambda *states: True)
    daemon = Daemon(
        parse_config(CONFIG),
        backend,
        surface,
        path,
        capture_command=QUIET,
        live_socket=socket_dir / "live.sock",
        processes=frozenset,
    )
    counts = Counts(daemon, surface, backend)
    for module in (holds_module, simulation_module):
        resolve = module.resolve

        def counting(*args: Any, resolve: Callable[..., Any] = resolve) -> Any:
            counts.resolves += 1
            return resolve(*args)

        monkeypatch.setattr(module, "resolve", counting)

    async def capture(*args: object) -> None:
        counts.captures += 1
        await asyncio.Event().wait()

    monkeypatch.setattr(meter_module, "capture", capture)
    assert daemon.live is not None
    snapshot = daemon.live._snapshot  # pyright: ignore[reportPrivateUsage]

    def counting_snapshot() -> Any:
        counts.snapshots += 1
        return snapshot()

    daemon.live._snapshot = counting_snapshot  # pyright: ignore[reportPrivateUsage]
    strips = daemon.live._strips  # pyright: ignore[reportPrivateUsage]
    assert strips is not None

    def counting_strips() -> Any:
        counts.strips += 1
        return strips()

    daemon.live._strips = counting_strips  # pyright: ignore[reportPrivateUsage]
    yield counts


async def settled(counts: Counts) -> None:
    """Until the slots stepped and the faders arrived."""
    await asyncio.sleep(BATCH * 2)
    await counts.surface.settled()
    await asyncio.sleep(0.05)


@contextmanager
def profiled(event: str) -> Iterator[None]:
    """Profiles the block if `BENCH_PROFILE` names the event."""
    if event != PROFILE:
        yield
        return
    profile = cProfile.Profile()
    profile.enable()
    try:
        yield
    finally:
        profile.disable()
        pstats.Stats(profile).sort_stats("cumulative").print_stats(40)


def timed(call: Callable[[], object], runs: int = RUNS * 40) -> float:
    """The median seconds of a call."""
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        call()
        times.append(time.perf_counter() - start)
    return statistics.median(times)


def report_counts(event: str, counts: dict[str, int], per: int = 1) -> None:
    for name, value in counts.items():
        report(f"{event}: {name}", value / per, "count")


@pytest.mark.looptime(False)
async def test_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parse = []
    for _ in range(RUNS * 4):
        start = time.perf_counter()
        parse_config(CONFIG)
        parse.append(time.perf_counter() - start)
    report("parsing the configuration", statistics.median(parse) * 1000, "ms")
    ready: list[float] = []
    shown: list[float] = []
    for run in range(RUNS):
        notified = asyncio.Event()

        def notify(*states: str, notified: asyncio.Event = notified) -> bool:
            if "READY=1" in states:
                notified.set()
            return True

        monkeypatch.setattr(lifecycle_module.systemd, "notify", notify)
        surface = RecordingSurface()
        start = time.perf_counter()
        daemon = Daemon(
            parse_config(CONFIG),
            FakeBackend((audio(),)),
            surface,
            None,
            capture_command=QUIET,
            live_socket=tmp_path / f"{run}.sock",
            processes=frozenset,
        )
        task = asyncio.create_task(daemon.run())
        await notified.wait()
        ready.append(time.perf_counter() - start)
        await until(lambda daemon=daemon: daemon.slots.active.result is not None)
        shown.append(time.perf_counter() - start)
        daemon.stop()
        await task
    report("start: to READY (fakes, without imports)", statistics.median(ready) * 1000, "ms")
    report("start: to the first step of the slots (fakes)", statistics.median(shown) * 1000, "ms")


async def meter_ticks(counts: Counts, times: list[float]) -> None:
    """The meters show a level on each strip TICKS times, as every METER_INTERVAL while audio plays."""
    for tick in range(TICKS):
        for meter in counts.daemon.desk.meters:
            meter.feed(0.3 + (tick % 5) / 10)
        start = time.perf_counter()
        counts.daemon.desk.show_meters()
        # the live view sends what changed once the loop gets to it
        await asyncio.sleep(0)
        times.append(time.perf_counter() - start)


@pytest.mark.looptime(False)
async def test_events(tmp_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with counted(monkeypatch, tmp_path, socket_dir) as counts:
        daemon, backend = counts.daemon, counts.backend
        task = asyncio.create_task(daemon.run())
        await until(lambda: backend.on_state is not None)
        on_state = backend.on_state
        assert on_state is not None
        on_state(audio())
        await settled(counts)
        # the GUI watches: every change makes a snapshot of the live view
        reader, writer = await asyncio.open_unix_connection(str(socket_dir / "live.sock"), limit=2**24)

        async def drain() -> None:
            while await reader.readline():
                pass

        draining = asyncio.create_task(drain())
        await settled(counts)

        # the meters: every METER_INTERVAL, while audio plays
        mark = counts.mark()
        times = []
        with profiled("meter"):
            await meter_ticks(counts, times)
        report("meter tick, with the GUI watching", statistics.median(times) * 1000, "ms")
        report_counts("meter tick", counts.since(mark), TICKS)

        # what a change sent to the GUI costs: the snapshot, and its line of JSON
        snapshot = counts.daemon.snapshot()
        report("live view: building a snapshot", timed(counts.daemon.snapshot) * 1000, "ms")
        report("live view: encoding a snapshot", timed(lambda: encode(snapshot)) * 1000, "ms")

        # a step of the slots on its own (every PROCESS_INTERVAL, and after each change)
        times = []
        with profiled("step"):
            for _ in range(RUNS * 20):
                start = time.perf_counter()
                daemon.step()
                times.append(time.perf_counter() - start)
        report("step of the slots", statistics.median(times) * 1000, "ms")
        await settled(counts)

        # a new state of the sound server: one application's volume changed
        times = []
        for run in range(RUNS):
            mark = counts.mark()
            start = time.perf_counter()
            on_state(audio(61 + run))
            await asyncio.sleep(0)
            times.append(time.perf_counter() - start)
            await settled(counts)
        report("new state of the sound server", statistics.median(times) * 1000, "ms")
        report_counts("new state", counts.since(mark))

        # the same state again (e.g. an event that changed nothing the daemon shows)
        mark = counts.mark()
        on_state(audio(61 + RUNS - 1))
        await settled(counts)
        report_counts("unchanged state", counts.since(mark))

        # a mode, and back
        times = []
        for mode in ("gaming", "auto") * RUNS:
            mark = counts.mark()
            start = time.perf_counter()
            daemon.on_request(None, SetMode(mode))
            await asyncio.sleep(0)
            times.append(time.perf_counter() - start)
            await settled(counts)
        report("mode switch", statistics.median(times) * 1000, "ms")
        report_counts("mode switch", counts.since(mark))

        # a reload of a changed file
        times = []
        assert daemon.config_path is not None
        for run in range(RUNS):
            daemon.config_path.write_text(CONFIG.replace('label = "Main"', f'label = "Main{run}"'))
            mark = counts.mark()
            start = time.perf_counter()
            assert daemon.reload()
            await asyncio.sleep(0)
            times.append(time.perf_counter() - start)
            await settled(counts)
        report("reload", statistics.median(times) * 1000, "ms")
        report_counts("reload", counts.since(mark))

        draining.cancel()
        await asyncio.gather(draining, return_exceptions=True)
        writer.close()
        await writer.wait_closed()
        daemon.stop()
        await task


class Watcher:
    """
    A client of the live view that reads every line, counts it and takes it as the GUI does: whole snapshots, or with
    `stream` the stream (`Follower`).
    """

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, stream: bool) -> None:
        self.reader, self.writer = reader, writer
        self.stream = stream
        self.follower = Follower()
        self.snapshot: Snapshot | None = None
        self.lines = 0
        self.bytes = 0

    async def read(self) -> None:
        while line := await self.reader.readline():
            self.lines += 1
            self.bytes += len(line)
            message = decode_message(line)
            if isinstance(message, Snapshot) and not self.stream:
                self.snapshot = message
            elif isinstance(message, Snapshot | StreamSnapshot | StripChanged | MetersChanged | PartChanged):
                if (request := self.follower.take(message)) is not None:
                    self.writer.write(encode_request(request))
                self.snapshot = self.follower.snapshot


SOUND_SECONDS = 10
"""Seconds of sound on every strip in the scenario of the meters."""


async def live_scenario(
    name: str, counts: Counts, watcher: Watcher | None, action: Callable[[], Coroutine[Any, Any, None]]
) -> None:
    """
    What `action` costs the live view, with one client connected (or none, for what the rest of the daemon costs):
    snapshots built (whole, and of the strips only), lines and bytes it got, and the CPU time of the process (the
    daemon and the client that reads and decodes).
    """
    client = "no client" if watcher is None else "stream" if watcher.stream else "snapshots"
    await settled(counts)
    await asyncio.sleep(1)
    snapshots, strips = counts.snapshots, counts.strips
    lines, size = (0, 0) if watcher is None else (watcher.lines, watcher.bytes)
    cpu = time.process_time()
    with profiled(f"live-{client}"):
        await action()
    await settled(counts)
    # until the client read everything
    await asyncio.sleep(1)
    cpu = time.process_time() - cpu
    report(f"live view ({client}), {name}: CPU time", cpu * 1000, "ms")
    if watcher is None:
        return
    report(f"live view ({client}), {name}: snapshots built", counts.snapshots - snapshots, "count")
    report(f"live view ({client}), {name}: strips built", counts.strips - strips, "count")
    report(f"live view ({client}), {name}: lines sent", watcher.lines - lines, "count")
    report(f"live view ({client}), {name}: bytes sent", watcher.bytes - size, "bytes")
    # the client sees what the daemon shows
    assert watcher.snapshot is not None
    shown = counts.daemon.snapshot()
    assert watcher.snapshot == shown


@pytest.mark.parametrize("stream", [None, False, True], ids=["no client", "snapshots", "stream"])
async def test_live_view(
    tmp_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch, stream: bool | None
) -> None:
    """
    The live view while things happen, in virtual time (the counts are exact): a volume that makes a fader glide, a
    mode switch, and sound playing on every strip; for a client of whole snapshots, one of the stream, and none.
    """
    with counted(monkeypatch, tmp_path, socket_dir) as counts:
        daemon, backend = counts.daemon, counts.backend
        task = asyncio.create_task(daemon.run())
        await until(lambda: backend.on_state is not None)
        on_state = backend.on_state
        assert on_state is not None
        on_state(audio())
        await settled(counts)
        watcher: Watcher | None = None
        reading: asyncio.Task[None] | None = None
        if stream is not None:
            reader, writer = await asyncio.open_unix_connection(str(socket_dir / "live.sock"), limit=2**24)
            watcher = Watcher(reader, writer, stream)
            reading = asyncio.create_task(watcher.read())

        async def volume() -> None:
            on_state(audio(speaker=80))

        async def mode() -> None:
            daemon.on_request(None, SetMode("gaming"))

        async def sound() -> None:
            for tick in range(round(SOUND_SECONDS / METER_INTERVAL)):
                for meter in daemon.desk.meters:
                    meter.feed(0.3 + (tick % 5) / 10)
                await asyncio.sleep(METER_INTERVAL)

        await live_scenario("a volume that glides a fader", counts, watcher, volume)
        await live_scenario("a mode switch", counts, watcher, mode)
        await live_scenario(f"{SOUND_SECONDS} s of sound on every strip", counts, watcher, sound)

        if watcher is not None and reading is not None:
            reading.cancel()
            await asyncio.gather(reading, return_exceptions=True)
            watcher.writer.close()
            await watcher.writer.wait_closed()
        daemon.stop()
        await task


class CountingPulse(FakePulse):
    """A fake pulsectl connection that counts the calls of each kind."""

    def __init__(self, streams: int) -> None:
        super().__init__()
        self.sink_inputs = [
            sink_input(100 + i, {"application.name": f"App{i}", "application.process.binary": f"app{i}"})
            for i in range(streams)
        ]
        self.counted: dict[str, int] = {}

    def __getattribute__(self, name: str) -> Any:
        if name.endswith(("_list", "_info")):
            counted = object.__getattribute__(self, "counted")
            counted[name] = counted.get(name, 0) + 1
        return object.__getattribute__(self, name)


@pytest.mark.looptime(False)
async def test_sound_server_snapshot() -> None:
    pulse = CountingPulse(streams=40)
    state = await PulseBackend.snapshot(pulse)
    pulse.counted.clear()
    times = []
    for _ in range(RUNS * 20):
        start = time.perf_counter()
        state = await PulseBackend.snapshot(pulse)
        times.append(time.perf_counter() - start)
    report("sound server snapshot (40 streams)", statistics.median(times) * 1000, "ms")
    report("sound server snapshot: pulsectl calls", sum(pulse.counted.values()) / (RUNS * 20), "count")
    objects = len(state.outputs) + len(state.inputs) + len(state.streams) + len(state.captures) + len(state.cards)
    report("sound server snapshot: objects built", objects, "count")
