"""
The daemon when one of its parts fails: a strip's bug stays in the strip, the slots and the sound server start again,
a reload that fails keeps what ran, and only the surface or the slots failing again and again end the daemon.
"""

import asyncio
import logging
from pathlib import Path
from typing import Any

import pytest

from tests.support.audio import FakeBackend, output
from tests.support.daemon import SPEAKER, STATE, Notifications, make
from tests.support.hardware import RecordingSurface
from tests.support.waiting import until
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.daemon import lifecycle as daemon_module
from xtouch_daemon.daemon.binder import SlotMixer
from xtouch_daemon.system.tasks import ComponentFailed

BOTH = (
    SPEAKER
    + """[channel.phones]
type = "output"
device = "phones"
label = "Phones"
"""
).replace('1 = "speaker"', '1 = "speaker"\n2 = "phones"')
TWO = AudioState(outputs=(output("speaker", 50), output("phones", 30)), default_output="speaker")


async def test_a_strip_that_fails_on_news_of_the_sound_server_keeps_it_and_the_other_strips_going(
    config_path: Path, surface: RecordingSurface, notifications: Notifications
) -> None:
    config_path.write_text(BOTH)
    backend = FakeBackend((TWO,))
    daemon = make(config_path, surface, backend)
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[1].text == ["Phones", "30%"])

    def broken(state: AudioState) -> None:
        raise KeyError("a stream with odd properties")

    tell = backend.on_state
    assert tell is not None
    speaker = daemon.mixer.channels["speaker"]
    speaker.update = broken  # type: ignore[method-assign]
    tell(AudioState(outputs=(output("speaker", 60), output("phones", 40)), default_output="speaker"))
    await until(lambda: surface.strips[1].text == ["Phones", "40%"])

    del speaker.update
    tell(AudioState(outputs=(output("speaker", 70), output("phones", 40)), default_output="speaker"))
    await until(lambda: surface.strips[0].text == ["Speaker", "70%"])
    assert not task.done()
    assert daemon.supervisor.all_restarts() == {}
    daemon.stop()
    await task


async def test_a_sound_server_that_fails_starts_again_and_the_status_tells_it(
    config_path: Path, surface: RecordingSurface, notifications: Notifications
) -> None:
    class BrokenOnce(FakeBackend):
        runs = 0

        async def run(self, on_state: Any) -> None:
            self.runs += 1
            if self.runs == 1:
                raise RuntimeError("broken")
            await super().run(on_state)

    daemon = make(config_path, surface, BrokenOnce((STATE,)))
    task = asyncio.create_task(daemon.run())
    await until(
        lambda: (
            "STATUS=waiting for X-Touch-Ext, waiting for the sound server, sound server backing off "
            "(1 restart)" in notifications.states()
        )
    )
    assert [(part.name, part.state, part.error) for part in daemon.snapshot().failing] == [
        ("sound server", "backing off", "RuntimeError: broken")
    ]

    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])
    assert daemon.snapshot().failing == ()
    daemon.stop()
    await task


async def test_the_slots_start_again_after_a_failure(
    config_path: Path, surface: RecordingSurface, notifications: Notifications
) -> None:
    daemon = make(config_path, surface, FakeBackend((STATE,)))
    step = daemon.step
    steps = 0

    def broken_once() -> None:
        nonlocal steps
        steps += 1
        if steps == 1:
            raise RuntimeError("a pin to a vanished node")
        step()

    daemon.step = broken_once  # type: ignore[method-assign]
    task = asyncio.create_task(daemon.run())
    await until(lambda: daemon.supervisor.all_restarts() == {"slots": 1})

    daemon.wake_slots()
    await until(lambda: steps >= 2)
    assert not task.done()
    daemon.stop()
    await task


async def test_a_surface_that_keeps_failing_ends_the_daemon(
    config_path: Path, surface: RecordingSurface, notifications: Notifications
) -> None:
    async def broken() -> None:
        raise OSError("the device is broken")

    surface.run = broken  # type: ignore[method-assign]
    daemon = make(config_path, surface, FakeBackend((STATE,)))

    with pytest.raises(ComponentFailed, match="surface failed 5 times"):
        await daemon.run()

    assert ("STATUS=waiting for X-Touch-Ext, sound server connected, surface failed (5 restarts)",) in notifications
    assert notifications[-1] == ("STOPPING=1",)


async def test_a_configuration_that_fails_to_run_keeps_the_one_before_and_the_watch_of_the_file(
    config_path: Path,
    surface: RecordingSurface,
    notifications: Notifications,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(daemon_module, "FILE_CHECK", 0.05)

    def mixer(*args: Any, **kwargs: Any) -> SlotMixer:
        config = args[2]
        if config.slots.channels["speaker"].label == "Boxes":
            raise RuntimeError("a strip that can't be built")
        return SlotMixer(*args, **kwargs)

    monkeypatch.setattr(daemon_module, "SlotMixer", mixer)
    daemon = make(config_path, surface, FakeBackend((STATE,)))
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])

    config_path.write_text(SPEAKER.replace('"Speaker"', '"Boxes"'))
    await until(lambda: "the new one could not be used" in caplog.text)
    assert surface.strips[0].text == ["Speaker", "50%"]
    assert daemon.reloads[False] == 1
    with caplog.at_level(logging.ERROR):
        assert "running the configuration failed: RuntimeError: a strip that can't be built" in caplog.text

    # the watch goes on
    config_path.write_text(SPEAKER.replace('"Speaker"', '"Desk"'))
    await until(lambda: surface.strips[0].text == ["Desk", "50%"])
    daemon.stop()
    await task
