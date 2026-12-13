"""
`simulate` and `observe`: the slots of a configuration in given states, the table of its outcomes, recording and
replaying observations.
"""

import json
from pathlib import Path

import pytest

from tests.support.audio import stream
from tests.support.cli import invoke
from tests.support.slots import EXAMPLE, OLDER
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.cli import slots as simulate_command
from xtouch_daemon.slots.inputs import Observation
from xtouch_daemon.slots.recording import read_log, to_line


def test_the_slots_and_why():
    result = invoke(
        "simulate", str(OLDER), "--state", "call", "--playing", "mpv", "--playing", "spotify", "--absent", "mic"
    )
    assert result.exit_code == 0
    assert result.output.splitlines()[:6] == [
        "1  out",
        "     game if gaming: doesn't hold (gaming is off)",
        "2  browser",
        "     - if gaming: doesn't hold (gaming is off)",
        "3  auto:mpv",
        "4  auto:spotify",
    ]
    # an absent channel keeps its place
    assert "8  mic" in result.output


def test_the_slots_as_json():
    data = json.loads(invoke("simulate", str(OLDER), "--playing", "mpv", "--json").output)
    assert data["slots"][2] == {
        "slot": 3,
        "shows": "auto:mpv",
        "channel": None,
        "pool": "auto",
        "member": "mpv",
        "why": data["slots"][2]["why"],
    }
    assert data["slots"][2]["why"][-1].startswith("shows")


def test_a_replay(tmp_path: Path):
    log = tmp_path / "log.jsonl"
    lines = [
        to_line(0, Observation()),
        to_line(10, Observation(processes=frozenset({"reaper"}))),
        to_line(12, Observation()),
        to_line(40, Observation()),
    ]
    log.write_text("\n".join(lines) + "\n")
    result = invoke("simulate", str(OLDER), "--replay", str(log))
    assert result.exit_code == 0
    output = result.output.splitlines()
    assert output[0].endswith("  gaming on (reaper runs)")
    assert "0.0 h replayed, 6 slot changes, 3 flaps" in output
    assert "gaming on for 12 s" in output
    assert output[-1].endswith(": slot 7: voip and back to auto")


def test_observe_records_until_interrupted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(simulate_command, "read_state", lambda name: AudioState(streams=(stream(1, "mpv", "mpv"),)))
    monkeypatch.setattr(simulate_command, "running_processes", lambda: frozenset({"reaper", "bash"}))
    monkeypatch.setattr(simulate_command, "read_voip", lambda path: None)
    sleeps: list[float] = []

    def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(simulate_command.time, "sleep", sleep)
    log = tmp_path / "log.jsonl"
    result = invoke("observe", str(log), "--interval", "5")
    assert result.exit_code == 0
    ((_, observation),) = read_log(log)
    assert observation.playing == ("mpv",)
    assert observation.processes == {"reaper"}
    assert sleeps == [5, 5]


def test_check_config_shows_the_table_of_slots():
    result = invoke("check-config", "-c", str(EXAMPLE))
    assert result.exit_code == 0
    assert "What the slots show:" in result.output
    assert "gaming and call" in result.output


def test_simulate_fills_the_pools_of_applications_of_the_file(tmp_path: Path):
    path = tmp_path / "games.toml"
    path.write_text('[pool.games]\nkind = "apps"\nmatch = ["@games"]\n[slots]\n1 = ["games", "-"]\n')
    assert invoke("simulate", str(path), "--playing", "Cyberpunk2077.exe").output.startswith(
        "1  games:Cyberpunk2077.exe"
    )
