"""
The Mumble plugin (integrations/mumble), built with CMake and loaded into a fake Mumble (test/fake_mumble.c) that
calls its callbacks like Mumble does, against the daemon's `BridgeProvider`. Skipped without cmake and a C compiler.
"""

import asyncio
import json
import os
import subprocess
import tempfile
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from tests.support.leveling import CAN_LEVEL, leveled, peak
from tests.support.waiting import until
from xtouch_daemon.audio.loudness import leveling
from xtouch_daemon.config.loudness import SpeechConfig
from xtouch_daemon.voip import mumble
from xtouch_daemon.voip.bridge import BridgeProvider
from xtouch_daemon.voip.protocol import bridge_schema
from xtouch_daemon.voip.provider import Capability, Participant

OWN = {Capability.VOLUME, Capability.MUTE, Capability.LEVELS} | ({Capability.LEVELING} if CAN_LEVEL else set())
"""The capabilities of the plugin here."""

pytestmark = [
    pytest.mark.skipif(not mumble.can_build(), reason="needs cmake and a C compiler"),
    # a real plugin in a real process: it answers in real time
    pytest.mark.looptime(False),
]


@pytest.fixture(scope="module")
def built() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="xtd-mumble-") as directory:
        build = Path(directory)
        for command in (
            ["cmake", "-S", str(mumble.SOURCE_DIR), "-B", str(build), "-DXTD_TESTS=ON"],
            ["cmake", "--build", str(build)],
        ):
            subprocess.run(command, check=True, capture_output=True)
        yield build


class FakeMumble:
    """The fake Mumble with the plugin, driven line by line."""

    def __init__(self, process: asyncio.subprocess.Process):
        self.process = process

    async def line(self) -> str:
        assert self.process.stdout is not None
        return (await asyncio.wait_for(self.process.stdout.readline(), 5)).decode().strip()

    async def do(self, command: str) -> list[str]:
        """Runs a command of the script, returns what it printed."""
        assert self.process.stdin is not None
        self.process.stdin.write(command.encode() + b"\n")
        await self.process.stdin.drain()
        output: list[str] = []
        while (line := await self.line()) != "ok":
            output.append(line)
        return output

    async def collect(self, command: str, expected: list[str], seconds: float = 5) -> None:
        """Runs a command until all it printed together is `expected`."""
        output: list[str] = []
        for _ in range(int(seconds / 0.01)):
            output += await self.do(command)
            if output == expected:
                return
            if command != "record":
                output = []
            await asyncio.sleep(0.01)
        raise AssertionError(f"{command}: {output}")


class RecordingBridge(BridgeProvider):
    """The bridge, keeping the lines of the plugin."""

    def __init__(self, path: Path):
        super().__init__(path)
        self.lines: list[bytes] = []

    def _receive(self, plugin: Any, line: bytes) -> bool:
        self.lines.append(line)
        return super()._receive(plugin, line)


@pytest.fixture
async def setup(built: Path) -> AsyncIterator[tuple[RecordingBridge, FakeMumble]]:
    with tempfile.TemporaryDirectory(prefix="xtd-") as directory:
        path = Path(directory) / "voip.sock"
        provider = RecordingBridge(path)
        task = asyncio.create_task(provider.run())
        await until(path.exists, seconds=5)
        process = await asyncio.create_subprocess_exec(
            str(built / "fake_mumble"),
            str(built / mumble.LIBRARY_NAME),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            env={**os.environ, "XTOUCH_DAEMON_VOIP_SOCKET": str(path)},
        )
        host = FakeMumble(process)
        assert await host.line() == "plugin xtouch-daemon api 1.0.0 features 2"
        assert await host.line() == "ready"
        yield provider, host
        if process.returncode is None:
            assert await host.do("quit") == []
            assert await process.wait() == 0
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_the_plugin_tells_the_channel_and_takes_the_commands(setup: tuple[RecordingBridge, FakeMumble]):
    provider, host = setup
    seen: list[Participant | None] = []
    provider.subscribe(lambda: seen.append(provider.participant("mumble:2")))
    # connected before anyone is there
    await until(lambda: provider.connected, seconds=5)
    assert provider.client == "mumble"
    assert provider.capabilities == OWN
    assert provider.participants == ()

    await host.do("connect 1 5")
    await host.do("user 2 5 Alice")
    await host.do('user 3 5 Bob "the builder"')
    # in another channel
    await host.do("user 4 6 Carol")
    await until(lambda: [each.name for each in provider.participants] == ["Alice", 'Bob "the builder"'])
    assert provider.channel == "Channel 5"
    assert provider.participants[0] == Participant("mumble:2", "Alice", level=0.0, pre_fader_level=0.0)

    # who talks, and how loud
    await host.do("talk 2 1")
    assert await host.do("audio 2 0.5") == ["audio 0 0.500"]
    await until(lambda: Participant("mumble:2", "Alice", talking=True, level=0.5, pre_fader_level=0.5) in seen)
    # the level of what came since the line before
    await until(
        lambda: (
            provider.participant("mumble:2")
            == Participant("mumble:2", "Alice", talking=True, level=0.0, pre_fader_level=0.0)
        )
    )
    await host.do("talk 2 0")
    await until(
        lambda: provider.participant("mumble:2") == Participant("mumble:2", "Alice", level=0.0, pre_fader_level=0.0)
    )

    # the fader and Mute
    await provider.set_volume("mumble:2", 50)
    await until(lambda: getattr(provider.participant("mumble:2"), "volume", None) == 50)
    assert await host.do("audio 2 0.8") == ["audio 1 0.400"]
    await provider.set_volume("mumble:3", 500)
    await until(lambda: getattr(provider.participant("mumble:3"), "volume", None) == 200)
    # the level after the volume, and before it (with the next line: nobody talks)
    assert Participant("mumble:2", "Alice", volume=50, level=0.4, pre_fader_level=0.8) in seen
    # Mute is Mumble's local mute: Mumble fetches no audio of Alice then
    await provider.set_muted("mumble:2", True)
    await until(lambda: getattr(provider.participant("mumble:2"), "muted", False))
    await host.collect("record", ["requestLocalMute 2 1 0"])
    assert await host.do("audio 2 0.8") == ["audio muted"]
    # she talks, muted
    await host.do("talk 2 4")
    await until(lambda: getattr(provider.participant("mumble:2"), "talking", False))
    await host.do("talk 2 0")
    # someone the plugin does not know: nothing changes
    await provider.set_muted("mumble:9", True)
    assert await host.do("audio 9 0.8") == ["audio 0 0.800"]

    # the volume stays while people come and go
    await host.do("user 4 5 Carol")
    await until(lambda: len(provider.participants) == 3)
    assert provider.participant("mumble:2") == Participant(
        "mumble:2", "Alice", muted=True, volume=50, level=0.0, pre_fader_level=0.0
    )
    await host.do("leave 3")
    await until(lambda: [each.id for each in provider.participants] == ["mumble:2", "mumble:4"])
    # the user goes to another channel
    await host.do("user 1 6 me")
    await until(lambda: [each.name for each in provider.participants] == [])
    await host.do("disconnect")
    await until(lambda: provider.channel is None)

    # every line is what the schema of the bridge says a plugin sends, without keys it doesn't know
    schema = bridge_schema()
    plugin_state = jsonschema.Draft202012Validator({**schema, "$ref": "#/$defs/PluginState"})
    participant_keys = set(schema["$defs"]["ParticipantState"]["properties"])
    for line in provider.lines:
        state = json.loads(line)
        assert list(plugin_state.iter_errors(state)) == [], line
        assert set(state) <= set(schema["$defs"]["PluginState"]["properties"]), line
        assert all(set(each) <= participant_keys for each in state["participants"]), line


async def test_a_mute_set_in_mumble_lights_the_button(setup: tuple[RecordingBridge, FakeMumble]):
    provider, host = setup
    await host.do("connect 1 5")
    await host.do("user 2 5 Alice")
    # Carol comes muted (Mumble remembers the local mute of registered users)
    await host.do("user 3 6 Carol")
    await host.do("localmute 3 1")
    await host.do("user 3 5 Carol")
    await until(lambda: len(provider.participants) == 2)
    assert provider.participant("mumble:3") == Participant(
        "mumble:3", "Carol", muted=True, level=0.0, pre_fader_level=0.0
    )

    # Mumble has no event for it: the plugin reads it every POLL_MS (500 ms)
    loop = asyncio.get_running_loop()
    start = loop.time()
    await host.do("localmute 2 1")
    await until(lambda: getattr(provider.participant("mumble:2"), "muted", False))
    assert loop.time() - start < 1.5
    await host.do("localmute 2 0")
    await host.do("localmute 3 0")
    await until(lambda: [each.muted for each in provider.participants] == [False, False])
    # the plugin only read it
    assert await host.do("record") == []


async def test_a_mute_mumble_refuses_goes_back(setup: tuple[RecordingBridge, FakeMumble]):
    provider, host = setup
    await host.do("connect 1 5")
    await host.do("user 2 5 Alice")
    await until(lambda: len(provider.participants) == 1)
    await host.do("refuse 2")
    await provider.set_muted("mumble:2", True)

    await host.collect(
        "record", ["requestLocalMute 2 1 -1", "log xtouch-daemon: can't mute Alice in Mumble: Generic error"]
    )
    await until(
        lambda: provider.participant("mumble:2") == Participant("mumble:2", "Alice", level=0.0, pre_fader_level=0.0)
    )
    assert await host.do("audio 2 0.5") == ["audio 0 0.500"]


@pytest.mark.skipif(not CAN_LEVEL, reason="needs lilv and lsp-plugins-lv2")
async def test_the_plugin_levels_each_participant(setup: tuple[RecordingBridge, FakeMumble]):
    provider, host = setup
    provider.set_leveling(leveling(SpeechConfig()))
    await host.do("connect 1 5")
    await host.do("user 2 5 Alice")
    await host.do("user 3 5 Bob")
    await until(lambda: len(provider.participants) == 2, seconds=5)
    await leveled(host.do, "tone 2 0.03 100", lambda level: level > 0.035)
    # a quiet and a loud talker, after 4 seconds: the quiet one comes up, the loud one goes down, to about the same
    quiet = await peak(host.do, "tone 2 0.03 4000")
    loud = await peak(host.do, "tone 3 0.9 4000")
    assert quiet > 0.05
    assert loud < 0.2
    assert loud == pytest.approx(quiet, rel=0.5)
    # the volume comes on top
    await provider.set_volume("mumble:3", 50)
    await until(lambda: getattr(provider.participant("mumble:3"), "volume", None) == 50, seconds=5)
    assert await peak(host.do, "tone 3 0.9 1000") == pytest.approx(loud / 2, abs=0.02)

    # off: as they come
    provider.set_leveling(None)
    await leveled(host.do, "tone 2 0.03 100", lambda level: level == pytest.approx(0.03, abs=0.001))
    # on again: Alice starts at the gain she had
    provider.set_leveling(leveling(SpeechConfig()))
    assert await leveled(host.do, "tone 2 0.03 100", lambda level: level > 0.035) == pytest.approx(quiet, abs=0.02)
