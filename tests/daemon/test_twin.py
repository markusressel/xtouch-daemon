"""
The virtual twin on its own, without a daemon: its backend, its hands and what it does with its configuration.
"""

import asyncio
from collections.abc import AsyncIterator, Coroutine, Sequence
from typing import Any

from tests.support.waiting import until
from tests.support.watches import ProgramCommands
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.daemon.twin import Twin
from xtouch_daemon.hardware import protocol
from xtouch_daemon.slots.outcomes import Situation
from xtouch_daemon.slots.world import Names

CONFIG = """
[channel.out]
type = "output"
label = "Out"
color = "cyan"

[channel.game]
type = "apps"
match = ["mygame"]
label = "Game"

[state.gaming]
mode = true

[switching]
chord_action = "cycle_modes"
banner = 0

[slots]
1 = "out"
2 = ["game if gaming", "auto"]
"""
HOME = Situation("default", frozenset(), frozenset(), apps=1)


async def test_a_twin_steps_and_shows_its_strips():
    twin = Twin(parse_config(CONFIG), HOME, Names(apps=("Firefox",)))
    assert twin.view() is None
    task = asyncio.create_task(twin.run())
    try:
        await until(lambda: twin.view() is not None)
        view = twin.view()
        assert view is not None
        assert view.strips[0].text[0].strip() == "Out"
        assert view.strips[1].text[0].strip() == "Firefox"
        # and what its controls do now, as the controllers of the strips say it
        assert (view.strips[0].controls or {})["mute"] == "Mutes Out; again unmutes it."
        assert (view.strips[0].controls or {})["fader"] == "The volume of Out."
        assert (view.strips[1].controls or {})["fader"] == "The volume of Firefox."
        # a hand on the fader moves the twin's sound server, nothing else
        twin.play(protocol.FaderTouched(0, True))
        twin.play(protocol.FaderMoved(0, protocol.fader_value(0.25)))
        await until(lambda: twin.sound.state.outputs[0].volume != 100)
        twin.play(protocol.ButtonPressed(0, protocol.Button.MUTE, True))
        twin.play(protocol.EncoderTurned(0, 1))
        twin.play(protocol.EncoderPressed(0, True))
        twin.play(protocol.EncoderPressed(0, False))
        await asyncio.sleep(0.05)
    finally:
        task.cancel()
        twin.close()
        await twin.wait_closed()


async def test_a_twin_follows_a_new_situation_configuration_and_names():
    twin = Twin(parse_config(CONFIG), HOME)
    task = asyncio.create_task(twin.run())
    try:
        await until(lambda: twin.view() is not None)
        twin.set_situation(Situation("gaming", frozenset(), frozenset(), apps=1))
        await until(lambda: (view := twin.view()) is not None and view.slots.mode == "gaming")
        twin.set_names(Names(apps=("Spotify",)))
        await until(
            lambda: (
                (view := twin.view()) is not None and any(strip.text[0].strip() == "Spotify" for strip in view.strips)
            )
        )
        twin.reconfigure(parse_config(CONFIG.replace('"Out"', '"Boxes"')))
        await until(lambda: (view := twin.view()) is not None and view.strips[0].text[0].strip() == "Boxes")
        # the chord changes nothing: the situation is the GUI's
        twin._on_chord()
        assert twin.slots.mode == "gaming"
    finally:
        task.cancel()
        twin.close()
        await twin.wait_closed()


async def test_a_made_up_situation_alone_says_whether_a_custom_channel_is_there():
    config = '[channel.out]\ntype = "output"\nlabel = "Out"\n\n[channel.lamp]\ntype = "custom"\nlabel = "Lamp"\n'
    config += 'absent_after = 0\npresent = { watch = "lamp --watch" }\n\n[slots]\n1 = ["lamp if present", "out"]\n'
    commands = ProgramCommands()
    twin = Twin(parse_config(config), Situation(), clock=asyncio.get_running_loop().time, commands=commands)
    task = asyncio.create_task(twin.run())
    try:
        await until(lambda: (view := twin.view()) is not None and view.strips[0].text[0].strip() == "Lamp")
        # the real watch says the lamp is gone: the situation says it is there, and it is
        commands.print_to("lamp --watch", "")
        await until(lambda: twin.slots.absent == {"lamp"})
        await asyncio.sleep(2)
        view = twin.view()
        assert view is not None
        assert view.strips[0].text[0].strip() == "Lamp"
        # the world of now (no Simulate): the watch counts
        twin.set_situation(Situation(), real=True)
        await until(lambda: (view := twin.view()) is not None and view.strips[0].text[0].strip() == "Out")
    finally:
        task.cancel()
        twin.close()
        await twin.wait_closed()


class StartedCommands(ProgramCommands):
    """`ProgramCommands` that keep each task they start, and whose watches take a second to end."""

    def __init__(self) -> None:
        super().__init__()
        self.started: list[asyncio.Task[None]] = []

    def start(self, coroutine: Coroutine[Any, Any, None], name: str) -> asyncio.Task[None]:
        task = super().start(coroutine, name)
        self.started.append(task)
        return task

    async def lines(self, argv: Sequence[str]) -> AsyncIterator[str]:
        try:
            async for line in super().lines(argv):
                yield line
        finally:
            # as a real watch, it takes a moment to kill and wait for its program
            await asyncio.sleep(1)


async def test_a_closed_twin_waits_for_the_watches_of_its_programs():
    config = '[channel.lamp]\ntype = "custom"\nlabel = "Lamp"\nlcd = { watch = "lamp --watch" }\n[slots]\n1 = "lamp"\n'
    commands = StartedCommands()
    twin = Twin(parse_config(config), Situation(), commands=commands)
    task = asyncio.create_task(twin.run())
    await until(lambda: commands.watching("lamp --watch") == 1)
    task.cancel()
    twin.close()
    await twin.wait_closed()
    assert commands.started
    assert all(started.done() for started in commands.started)


async def test_a_twin_shows_parts_in_home_assistant_as_offline():
    """The twin has no MQTT: an audio channel with parts in Home Assistant runs, as while it is not there."""
    config = parse_config(
        CONFIG.replace('color = "cyan"', 'color = "homeassistant"\nlcd = "homeassistant"\nencoder = "homeassistant"')
        + '\n[mqtt]\nhost = "broker"\n'
    )
    twin = Twin(config, HOME)
    task = asyncio.create_task(twin.run())
    try:
        await until(lambda: (view := twin.view()) is not None and tuple(view.strips[0].text) == ("  Out", "offline"))
        twin.play(protocol.EncoderTurned(0, 1))
        await asyncio.sleep(0.05)
        view = twin.view()
        assert view is not None
        assert tuple(view.strips[0].text) == ("  Out", "offline")
    finally:
        task.cancel()
        twin.close()
        await twin.wait_closed()
