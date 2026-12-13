"""
Not as root: the commands that run something refuse root, the ones that only show something don't.
"""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from tests.support.cli import invoke
from xtouch_daemon import cli
from xtouch_daemon.cli.root import ALLOWED_AS_ROOT, REFUSED

GUARDED = sorted(set(cli.COMMANDS) - ALLOWED_AS_ROOT)


@pytest.fixture
def root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "geteuid", lambda: 0)


def test_the_commands_that_start_the_daemon_or_run_commands_are_guarded() -> None:
    assert {"run", "gui", "test", "check-config", "init-config", "install-service", "virtual-device"} <= set(GUARDED)
    assert set(cli.COMMANDS) >= ALLOWED_AS_ROOT


@pytest.mark.usefixtures("root")
@pytest.mark.parametrize("command", GUARDED)
def test_root_is_refused_before_the_command_does_anything(command: str) -> None:
    result = invoke(command, *(["x"] if command in ("why", "observe") else []))

    assert result.exit_code == 1
    assert REFUSED in result.output


SCRIPTS = {
    "xtouch-daemon": (["run"], "xtouch_daemon.cli.daemon", "_run"),
    "xtouch-mixer": ([], "xtouch_daemon.gui.quick.mixer.app", "run_mixer"),
}
"""
Every script of `[project.scripts]`: arguments of a command it runs that must refuse root, and the function that does
the work of that command (the test replaces it, so that a missing guard starts nothing).
"""


@pytest.mark.parametrize("script", sorted(SCRIPTS))
def test_every_script_refuses_root(script: str, tmp_path: Path) -> None:
    # a script runs its function without the group of cli/__init__.py, which guards the commands of `xtouch-daemon`;
    # in a fresh interpreter, so that no command guarded by another test hides a missing guard
    scripts = tomllib.loads((Path(__file__).parents[2] / "pyproject.toml").read_text())["project"]["scripts"]
    assert set(scripts) == set(SCRIPTS)
    module, function = scripts[script].split(":")
    arguments, worker, work = SCRIPTS[script]
    code = (
        "import os, sys, importlib\n"
        "os.geteuid = lambda: 0\n"
        f"setattr(importlib.import_module({worker!r}), {work!r}, lambda *args, **kwargs: sys.exit('RAN'))\n"
        f"sys.argv = {[script, *arguments]!r}\n"
        f"from {module} import {function}\n"
        f"{function}()"
    )
    # nothing of the machine, should it start anyway
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "XDG_RUNTIME_DIR": str(tmp_path),
        "QT_QPA_PLATFORM": "offscreen",
    }
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
    assert "RAN" not in result.stderr
    assert result.returncode == 1
    assert REFUSED in result.stderr
