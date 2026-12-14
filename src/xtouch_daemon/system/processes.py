"""
The processes that run, by name, for the `processes` of states and the strips that start an application
(`launch_when_running`).
"""

import os
import shutil
from collections.abc import Collection, Sequence
from pathlib import Path

PROC = Path("/proc")
SETPRIV = shutil.which("setpriv")
"""`setpriv` of util-linux, None where it is missing."""


def dies_with_parent(argv: Sequence[str], setpriv: str | None = SETPRIV) -> list[str]:
    """
    `argv` so that the kernel ends the process with SIGTERM when the thread that started it ends: also when its parent
    is killed (SIGKILL, the end of the session) and has no chance to end it. Unchanged without `setpriv`.
    `setpriv` instead of `preexec_fn`, which isn't safe in a process with threads.
    """
    if setpriv is None:
        return list(argv)
    return [setpriv, "--pdeathsig", "TERM", "--", *argv]


def alive(pid: int) -> bool:
    """Whether the process `pid` runs (also one of another user)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running_processes(proc: Path | None = None) -> frozenset[str]:
    """
    The names of the processes that run, in lower case: the name the kernel keeps (`comm`, at most 15 characters)
    and the file name of the program they were started as. `proc` is PROC by default. Kernel threads (no command
    line) are left out: their names would match rules by accident, e.g. "oom_reaper" for "reaper" (Steam's). So
    are Steam's install scripts (its `reaper` with `Install=1`, which runs them after a game was updated): they are
    no game that runs.
    """
    names: set[str] = set()
    # plain strings and open(): a scan reads two files of each of hundreds of processes every few seconds, and the
    # Path objects took a third of its time
    root = os.fspath(proc or PROC)
    for pid in os.listdir(root):
        if not pid.isdigit():
            continue
        try:
            with open(f"{root}/{pid}/cmdline", "rb") as file:
                arguments = file.read().split(b"\0")
            program = arguments[0]
            if not program:
                # a kernel thread, or a process that is ending
                continue
            if _install_script(program, arguments):
                continue
            with open(f"{root}/{pid}/comm", encoding="utf-8", errors="replace") as file:
                names.add(file.read().strip().lower())
        except OSError:
            # it ended in the meantime, or belongs to someone else
            continue
        names.add(Path(program.decode(errors="replace")).name.lower())
    names.discard("")
    return frozenset(names)


def names_of(pids: Collection[int], proc: Path | None = None) -> frozenset[str]:
    """The names of the processes `pids`, as `running_processes()` has them; none for one that ended."""
    names: set[str] = set()
    for pid in pids:
        entry = (proc or PROC) / str(pid)
        try:
            program = (entry / "cmdline").read_bytes().split(b"\0")[0]
            names.add((entry / "comm").read_text(encoding="utf-8", errors="replace").strip().lower())
        except OSError:
            continue
        names.add(Path(program.decode(errors="replace")).name.lower())
    names.discard("")
    return frozenset(names)


def _install_script(program: bytes, arguments: list[bytes]) -> bool:
    """Steam's `reaper` running the install scripts of a game (`SteamLaunch AppId=... Install=1 -- ...`)."""
    if Path(program.decode(errors="replace")).name != "reaper" or b"SteamLaunch" not in arguments:
        return False
    # its own arguments end at "--", the command it runs follows
    own = arguments[: arguments.index(b"--")] if b"--" in arguments else arguments
    return b"Install=1" in own


def process_matching(patterns: Collection[str], processes: Collection[str]) -> str | None:
    """A process whose name contains one of the patterns (tried in order, ignoring case); None for none."""
    for pattern in patterns:
        process = next((name for name in sorted(processes) if pattern.lower() in name), None)
        if process is not None:
            return process
    return None


def descends_from(pid: int, ancestor: int, proc: Path | None = None) -> bool:
    """Whether the process `pid` is `ancestor` or one of its children (at any depth), as `/proc` (`proc`) has them."""
    seen: set[int] = set()
    while pid > 1 and pid not in seen:
        if pid == ancestor:
            return True
        seen.add(pid)
        try:
            stat = ((proc or PROC) / str(pid) / "stat").read_text()
        except OSError:
            return False
        # after the name in parentheses (which may hold spaces and parentheses): the state, then the parent
        pid = int(stat[stat.rindex(")") + 2 :].split()[1])
    return False
