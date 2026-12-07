"""EasyEffects through its socket: the LEDs follow it, a press switches it and shows at once, without it nothing."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from tests.support.easyeffects import FakeEasyEffects
from xtouch_daemon.config.bindings import EasyEffectsBinding
from xtouch_daemon.strips.entity import EasyEffectsLine
from xtouch_daemon.system.commands import CommandError, Commands
from xtouch_daemon.system.easyeffects import EasyEffects

EFFECTS = EasyEffectsBinding(easyeffects="effects")
NIGHT = EasyEffectsBinding(easyeffects="preset", preset="night")


@pytest.fixture
async def fake(socket_dir: Path) -> AsyncIterator[FakeEasyEffects]:
    fake = FakeEasyEffects(socket_dir / "EasyEffectsServer")
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture
async def commands(socket_dir: Path) -> AsyncIterator[Commands]:
    easyeffects = EasyEffects(socket_dir / "EasyEffectsServer", every=5.0)
    yield Commands(easyeffects=easyeffects)
    await easyeffects.close()


async def test_a_press_shows_on_the_led_before_the_next_round(fake: FakeEasyEffects, commands: Commands) -> None:
    line = EasyEffectsLine(EFFECTS, commands)
    await asyncio.sleep(0.1)
    assert line.line == "on"

    await commands.press_easyeffects(EFFECTS)
    await asyncio.sleep(0.1)  # far less than `every`

    assert fake.bypass
    assert line.line == "off"
    line.close()


async def test_a_preset_is_lit_while_it_is_the_one_loaded_last(fake: FakeEasyEffects, commands: Commands) -> None:
    line = EasyEffectsLine(NIGHT, commands)
    await asyncio.sleep(0.1)
    assert line.line == "off"

    await commands.press_easyeffects(NIGHT)
    await asyncio.sleep(0.1)
    assert "load_preset:output:night" in fake.told
    assert line.line == "on"

    fake.presets["output"] = "music"  # loaded in its window
    await asyncio.sleep(5.0)
    assert line.line == "off"
    line.close()


async def test_without_easyeffects_the_led_is_dark_and_a_press_says_so(commands: Commands) -> None:
    line = EasyEffectsLine(EFFECTS, commands)
    await asyncio.sleep(0.1)
    assert line.line is None

    with pytest.raises(CommandError, match="does not run"):
        await commands.press_easyeffects(EFFECTS)
    line.close()
