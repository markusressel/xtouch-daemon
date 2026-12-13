"""
`gui`.
"""

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from click.testing import CliRunner

import xtouch_daemon
import xtouch_daemon.gui
from tests.support.cli import invoke
from xtouch_daemon import cli
from xtouch_daemon.cli import editor
from xtouch_daemon.gui.splash import Splash


@pytest.fixture(autouse=True)
def no_splash(monkeypatch: pytest.MonkeyPatch) -> None:
    """The splash screen would be a window on the display of the machine."""
    monkeypatch.setattr(editor.Splash, "show", classmethod(lambda cls, version: Splash(None)))


@pytest.fixture
def without_gui_modules(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """
    The modules of the GUI are not imported yet, and after the test they are the ones from before: the test imports new
    ones, which would stay (in sys.modules and as attributes of their packages) beside the old ones of other tests.
    """
    before = set(sys.modules)
    monkeypatch.setattr(xtouch_daemon, "gui", xtouch_daemon.gui)
    for name in [name for name in sys.modules if name.startswith("xtouch_daemon.gui")]:
        monkeypatch.delitem(sys.modules, name)
    yield
    for name in set(sys.modules) - before:
        if name.startswith("xtouch_daemon.gui"):
            del sys.modules[name]


def test_the_gui_starts_with_the_configuration(config_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import xtouch_daemon.gui.quick.app

    paths: list[Path] = []

    def run_gui(path: Path, times: object, shown: object) -> int:
        paths.append(path)
        return 0

    monkeypatch.setattr(xtouch_daemon.gui.quick.app, "run_quick", run_gui)

    assert invoke("gui").exit_code == 0
    assert invoke("gui", "-c", "/tmp/other.toml").exit_code == 0
    assert paths == [config_home, Path("/tmp/other.toml")]


def test_the_gui_reports_a_file_it_can_not_edit(tmp_path: Path) -> None:
    path = tmp_path / "broken.toml"
    path.write_text("[device")

    result = CliRunner().invoke(cli.main, ["gui", "-c", str(path)])

    assert result.exit_code == 1
    assert f"Error: {path} is not valid TOML" in result.output


@pytest.mark.parametrize("package", ["PyQt6", "qtawesome", "tomlkit"])
@pytest.mark.usefixtures("without_gui_modules")
def test_without_the_gui_extra_it_says_how_to_install_it(monkeypatch: pytest.MonkeyPatch, package: str) -> None:
    # as if it was not installed: its modules that are imported already too
    for name in [name for name in sys.modules if name.startswith(f"{package}.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setitem(sys.modules, package, None)

    result = CliRunner().invoke(cli.main, ["gui"])

    assert result.exit_code == 1
    assert "the GUI needs the gui extra" in result.output
    assert "install the package xtouch-daemon-gui-bin" in result.output
    assert "uv tool install --force './xtouch-daemon[gui]'" in result.output
