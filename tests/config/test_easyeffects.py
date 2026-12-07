"""
`easyeffects` as the action and the LED of a button: the programs it stands for, run against a fake `pgrep` and a
fake `easyeffects` (it prints 2 for effects on, 1 for bypassed, as `easyeffects -b 3` does).
"""

import stat
from pathlib import Path

import pytest

from xtouch_daemon.config.bindings import RunAction, WatchBinding
from xtouch_daemon.config.buttons import ButtonConfig
from xtouch_daemon.system.commands import CommandError, Commands

pytestmark = pytest.mark.looptime(False)


def script(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def bin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A directory first in PATH with `pgrep` (it finds EasyEffects), and `easyeffects` that logs its calls."""
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    script(tmp_path / "pgrep", "exit 0")
    script(tmp_path / "easyeffects", f'echo "$@" >> {tmp_path}/calls; [ "$1" = -b ] && cat {tmp_path}/state || true')
    (tmp_path / "state").write_text("2")
    return tmp_path


def parsed(**table: str) -> ButtonConfig:
    return ButtonConfig.model_validate(table)


def test_the_words_become_programs() -> None:
    button = parsed(press="easyeffects", led="easyeffects")
    assert isinstance(button.press, RunAction)
    assert isinstance(button.led, WatchBinding)
    assert button.led.poll is not None


async def test_the_press_toggles_the_bypass(bin: Path) -> None:
    button = parsed(press="easyeffects")
    assert isinstance(button.press, RunAction)
    await Commands().run(button.press.run)
    assert (bin / "calls").read_text() == "--bypass-toggle\n"


async def test_the_press_says_when_easyeffects_does_not_run(bin: Path) -> None:
    script(bin / "pgrep", "exit 1")
    button = parsed(press="easyeffects")
    assert isinstance(button.press, RunAction)
    with pytest.raises(CommandError, match="does not run"):
        await Commands().run(button.press.run)
    assert not (bin / "calls").exists()


@pytest.mark.parametrize(("state", "line"), [("2", "on"), ("1", "off")])
async def test_the_led_follows_the_bypass(bin: Path, state: str, line: str) -> None:
    (bin / "state").write_text(state)
    led = parsed(led="easyeffects").led
    assert isinstance(led, WatchBinding)
    assert led.poll is not None
    assert (await Commands().output(led.poll, 5)).strip() == line


async def test_the_led_is_off_while_easyeffects_does_not_run(bin: Path) -> None:
    script(bin / "pgrep", "exit 1")
    led = parsed(led="easyeffects").led
    assert isinstance(led, WatchBinding)
    assert led.poll is not None
    assert (await Commands().output(led.poll, 5)).strip() == "off"
    assert not (bin / "calls").exists()
