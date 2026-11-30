"""
`mumble-plugin`.
"""

from pathlib import Path

import pytest
from click.testing import CliRunner

from tests.support.cli import invoke
from xtouch_daemon import cli
from xtouch_daemon.voip import mumble


def test_mumble_plugin_builds_and_installs(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(mumble, "build", lambda: calls.append("build") or Path("/b.mumble_plugin"))

    def install(rebuild: bool) -> str:
        calls.append(f"install {rebuild}")
        return "Mumble asks"

    monkeypatch.setattr(mumble, "install", install)
    assert invoke("mumble-plugin", "--build").output == "Built /b.mumble_plugin\n"
    assert invoke("mumble-plugin", "--install").output == "Mumble asks\n"
    assert invoke("mumble-plugin", "--install", "--build").output == "Mumble asks\n"
    assert calls == ["build", "install False", "install True"]

    def fails(rebuild: bool) -> str:
        raise mumble.MumbleError("Mumble is not installed")

    monkeypatch.setattr(mumble, "install", fails)
    result = CliRunner().invoke(cli.main, ["mumble-plugin", "--install"])
    assert result.exit_code == 1
    assert "Error: Mumble is not installed" in result.output
