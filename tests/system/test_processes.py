"""
The processes that run, from /proc.
"""

import subprocess
import sys
import time
from pathlib import Path

import pytest

from xtouch_daemon.system.processes import SETPRIV, alive, descends_from, dies_with_parent, names_of, running_processes


def test_running_processes_are_the_names_and_programs_of_proc(tmp_path: Path):
    for pid, comm, cmdline in (
        ("12", "mumble\n", b"/usr/bin/mumble\0--multiple\0"),
        ("13", "Web Content\n", b"/usr/lib/firefox/firefox\0-contentproc\0"),
        # kernel threads have no command line: "oom_reaper" must not match a rule for Steam's "reaper"
        ("14", "oom_reaper\n", b""),
        ("17", "reaper\n", b"/home/me/.local/share/Steam/ubuntu12_32/reaper\0SteamLaunch\0"),
    ):
        (tmp_path / pid).mkdir()
        (tmp_path / pid / "comm").write_text(comm)
        (tmp_path / pid / "cmdline").write_bytes(cmdline)
    # gone in the meantime, and no process at all
    (tmp_path / "15").mkdir()
    (tmp_path / "self").mkdir()
    (tmp_path / "16").mkdir()
    (tmp_path / "16" / "comm").write_text("\n")
    (tmp_path / "16" / "cmdline").write_bytes(b"")
    assert running_processes(tmp_path) == {"mumble", "web content", "firefox", "reaper"}
    # the processes of windows, by their ids; one that ended has none
    assert names_of({13, 15, 99}, tmp_path) == {"web content", "firefox"}


def test_steams_install_scripts_are_no_running_game(tmp_path: Path):
    """After an update Steam runs the install scripts of a game through its reaper, with Install=1."""

    def scan(*commands: bytes) -> frozenset[str]:
        directory = tmp_path / str(len(list(tmp_path.iterdir())))
        directory.mkdir()
        for pid, command in enumerate(commands, start=10):
            (directory / str(pid)).mkdir()
            (directory / str(pid) / "comm").write_text(Path(command.split(b"\0")[0].decode()).name[:15] + "\n")
            (directory / str(pid) / "cmdline").write_bytes(command)
        return running_processes(directory)

    install = b"/s/reaper\0SteamLaunch\0AppId=314650\0Install=1\0--\0/s/proton\0run\0x.exe\0"
    assert scan(install, b"/s/reaper\0SteamLaunch\0Install=1\0") == frozenset()
    # a game, also one with Install=1 among its own arguments, and Install=1 without Steam's reaper
    assert scan(b"/s/reaper\0SteamLaunch\0AppId=1\0--\0/s/game\0Install=1\0") == {"reaper"}
    assert scan(b"/usr/bin/steam\0Install=1\0", b"/s/reaper\0Install=1\0") == {"steam", "reaper"}


def test_a_process_descends_from_its_parents(tmp_path: Path):
    # a browser (100) plays from a child (300) of a child (200); the name of a process may hold spaces and ")"
    for pid, name, parent in ((100, "brave", 1), (200, "brave (zygote)", 100), (300, "a) b", 200), (400, "other", 1)):
        (tmp_path / str(pid)).mkdir()
        (tmp_path / str(pid) / "stat").write_text(f"{pid} ({name}) S {parent} 1 1 0 -1\n")
    assert descends_from(300, 100, tmp_path)
    assert descends_from(100, 100, tmp_path)
    assert not descends_from(400, 100, tmp_path)
    # gone
    assert not descends_from(999, 100, tmp_path)


@pytest.mark.looptime(False)
@pytest.mark.skipif(SETPRIV is None, reason="needs setpriv of util-linux")
def test_a_process_started_to_die_with_its_parent_ends_when_the_parent_is_killed():
    # a parent that starts a child and is killed before it can end it (SIGKILL, the end of the session)
    script = (
        "import subprocess, sys\n"
        # the child says when it runs: setpriv armed the signal before it started the child's own program
        f"child = subprocess.Popen({dies_with_parent(['sh', '-c', 'echo ready; exec sleep 30'])!r}, "
        "stdout=subprocess.PIPE, text=True)\n"
        "child.stdout.readline()\n"
        "print(child.pid, flush=True)\n"
        "sys.stdin.read()\n"
    )
    parent = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert parent.stdout is not None
    child = int(parent.stdout.readline())
    assert alive(child)

    parent.kill()
    parent.wait()

    deadline = time.monotonic() + 5
    while alive(child) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not alive(child)
    assert parent.stdin is not None
    parent.stdin.close()
    parent.stdout.close()
