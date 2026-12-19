"""
The lifecycle of the daemon: starting, reloading, the device coming and going, stopping.
"""

import asyncio
import logging
import os
import signal
from collections.abc import Callable, Coroutine, Sequence
from pathlib import Path

import pytest

from tests.support.audio import FakeBackend
from tests.support.daemon import QUIET, SPEAKER, STATE, Notifications, make
from tests.support.hardware import RecordingSurface
from tests.support.simulator import MemoryPort
from tests.support.tasks import settle
from tests.support.waiting import until
from xtouch_daemon.audio.default_volume import DefaultVolume
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.config.values import FaderMotion, Pace
from xtouch_daemon.daemon import lifecycle as daemon_module
from xtouch_daemon.daemon.lifecycle import Daemon
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware import strip as strip_module
from xtouch_daemon.hardware import surface as surface_module
from xtouch_daemon.hardware.protocol import Button, Color, Led
from xtouch_daemon.hardware.surface import Surface
from xtouch_daemon.hardware.transport import AlsaPort, SocketPort
from xtouch_daemon.live.codec import decode, decode_message, encode_request
from xtouch_daemon.live.log import LogBuffer
from xtouch_daemon.live.messages import (
    LogLines,
    Reload,
    Reply,
    Snapshot,
    WatchLog,
    text_hash,
)
from xtouch_daemon.system.tasks import Tasks


async def test_the_daemon_runs_until_it_is_stopped_and_leaves_the_surface_dark(
    config_path: Path, surface: RecordingSurface, notifications: Notifications
) -> None:
    daemon = make(config_path, surface, FakeBackend((STATE,)))

    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])
    assert ("READY=1", "STATUS=waiting for X-Touch-Ext, waiting for the sound server") in notifications
    assert ("STATUS=waiting for X-Touch-Ext, sound server connected",) in notifications

    daemon.stop()
    await task

    assert notifications[-1] == ("STOPPING=1",)
    assert surface.strips[0].color == Color.BLACK
    assert surface.strips[0].text == ["", ""]
    assert daemon.mixer.desk.meters[0].targets == set()


async def test_a_state_of_the_sound_server_that_changes_nothing_sends_nothing_to_the_device(
    config_path: Path, surface: RecordingSurface, notifications: Notifications
) -> None:
    # the sound server sends a new state for every event, most change nothing the strips show
    backend = FakeBackend((STATE,))
    daemon = make(config_path, surface, backend)
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])
    await asyncio.sleep(1)
    await surface.settled()
    sent = len(surface.sent)
    assert backend.on_state is not None
    backend.on_state(STATE)
    await asyncio.sleep(1)
    assert surface.sent[sent:] == []
    daemon.stop()
    await task


async def test_the_gui_gets_the_log_of_the_daemon_from_its_start_on(
    config_path: Path,
    surface: RecordingSurface,
    socket_dir: Path,
    notifications: Notifications,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # as `--log-level info`
    caplog.set_level(logging.INFO)
    with LogBuffer().attached() as log:
        daemon = Daemon(
            parse_config(config_path.read_text()),
            FakeBackend((STATE,)),
            surface,
            config_path,
            capture_command=QUIET,
            live_socket=socket_dir / "live.sock",
            log=log,
        )
        task = asyncio.create_task(daemon.run())
        await until(lambda: (socket_dir / "live.sock").exists())
        reader, writer = await asyncio.open_unix_connection(socket_dir / "live.sock")

        writer.write(encode_request(WatchLog()))

        while not isinstance(message := decode_message(await asyncio.wait_for(reader.readline(), 1)), LogLines):
            pass
        assert message.backlog
        assert "Running with 1 channel, waiting for X-Touch-Ext" in [entry.message for entry in message.entries]
        writer.close()
        await writer.wait_closed()
        daemon.stop()
        await task


async def test_sigterm_stops_the_daemon(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, notifications: Notifications
) -> None:
    daemon = make(config_path, surface, backend)
    task = asyncio.create_task(daemon.run())
    await until(lambda: notifications)

    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(task, 1)

    assert "STOPPING=1" in notifications.states()


async def test_more_signals_while_stopping_do_not_cut_the_shutdown_short(
    config_path: Path,
    surface: RecordingSurface,
    notifications: Notifications,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    daemon = make(config_path, surface, FakeBackend((STATE,)))
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])
    await surface.settled()
    # the faders take a while to go down: signals come in meanwhile
    monkeypatch.setattr(strip_module, "FADER_SLOW_SMOOTH_TIME", 0.3)

    os.kill(os.getpid(), signal.SIGINT)
    await until(lambda: "STOPPING=1" in notifications.states())
    os.kill(os.getpid(), signal.SIGINT)
    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.wait_for(task, 5)

    assert "Stopping already" in caplog.text
    assert surface.faders(0)[-1] == 0
    assert surface.strips[0].text == ["", ""]


async def test_steps_of_the_stop_that_hang_are_logged_and_the_surface_still_goes_dark(
    config_path: Path,
    surface: RecordingSurface,
    notifications: Notifications,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    daemon = make(config_path, surface, FakeBackend((STATE,)))
    loop = asyncio.get_running_loop()
    cancelled: dict[str, float] = {}

    def hanging(what: str) -> Callable[..., Coroutine[None, None, None]]:
        async def hang(*_: object) -> None:
            try:
                await asyncio.Event().wait()
            finally:
                cancelled[what] = loop.time()

        return hang

    # a sound server that hangs: the loudness filters and the boosts take all the time they have
    monkeypatch.setattr(daemon.loudness, "close", hanging("loudness"))
    monkeypatch.setattr(daemon.boosts, "close", hanging("boosts"))
    monkeypatch.setattr(daemon.hass, "close", hanging("hass"))
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])

    start = loop.time()
    daemon.stop()
    await task

    audio = daemon_module.AUDIO_STEP_TIMEOUT
    assert {what: round(time - start, 6) for what, time in cancelled.items()} == {
        "loudness": audio,
        "boosts": 2 * audio,
    }
    assert "Stopping: ending the loudness filters took longer than 8 s, the stop goes on" in caplog.text
    # no time left for Home Assistant
    assert "Stopping: skipped closing Home Assistant, the stop took 16 s already" in caplog.text
    # the shutdown sequence has time of its own
    assert surface.strips[0].text == ["", ""]


async def test_sighup_loads_the_configuration_again(
    config_path: Path, surface: RecordingSurface, notifications: Notifications, monkeypatch: pytest.MonkeyPatch
) -> None:
    # not the watch of the file
    monkeypatch.setattr(daemon_module, "FILE_CHECK", 3600.0)
    daemon = make(config_path, surface, FakeBackend((STATE,)))
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text[0] == "Speaker")

    config_path.write_text(SPEAKER.replace('"Speaker"', '"Boxes"'))
    os.kill(os.getpid(), signal.SIGHUP)
    await until(lambda: surface.strips[0].text[0] == "Boxes")
    daemon.stop()
    await task

    states = notifications.states()
    assert states.index("RELOADING=1") < len(states) - states[::-1].index("READY=1") - 1


async def test_a_changed_file_is_loaded_once_it_rests(
    config_path: Path,
    surface: RecordingSurface,
    notifications: Notifications,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(daemon_module, "FILE_CHECK", 0.05)
    daemon = make(config_path, surface, FakeBackend((STATE,)))
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text[0] == "Speaker")

    # saved in an editor
    config_path.write_text(SPEAKER.replace('"Speaker"', '"Boxes"'))
    await until(lambda: surface.strips[0].text[0] == "Boxes")
    assert caplog.text.count("The configuration file changed, loading it") == 1

    # saved by the GUI, which reloads the daemon itself: loaded once
    config_path.write_text(SPEAKER.replace('"Speaker"', '"Desk"'))
    daemon.reload()
    # a file with errors: the configuration stays; a file that is gone is no change
    config_path.write_text('[channel.x]\ntype = "loud"\n')
    await until(lambda: "Keeping the current configuration" in caplog.text)
    config_path.unlink()
    await asyncio.sleep(0.3)
    daemon.stop()
    await task

    assert surface.strips[0].text == ["", ""]
    assert caplog.text.count("The configuration file changed, loading it") == 2
    assert daemon.file_config == parse_config(SPEAKER.replace('"Speaker"', '"Desk"'))
    # the GUI tells by it that the daemon took the file it reads
    assert daemon.file_taken == text_hash(SPEAKER.replace('"Speaker"', '"Desk"'))


async def test_a_reload_builds_new_strips_with_the_current_state(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, notifications: Notifications
) -> None:
    daemon = make(config_path, surface, backend)
    daemon.mixer.on_state(STATE)
    old = daemon.mixer

    config_path.write_text(SPEAKER.replace("cyan", "green"))
    assert daemon.reload()

    assert daemon.mixer is not old
    assert surface.strips[0].color == Color.GREEN
    assert surface.strips[0].text == ["Speaker", "50%"]
    assert notifications[-1][0] == "READY=1"
    daemon.mixer.close()
    daemon.stop()
    await settle()


async def test_a_configuration_with_errors_is_reported_and_the_current_one_kept(
    config_path: Path,
    surface: RecordingSurface,
    backend: FakeBackend,
    notifications: Notifications,
    caplog: pytest.LogCaptureFixture,
) -> None:
    daemon = make(config_path, surface, backend)
    old = daemon.mixer

    config_path.write_text('[channel.x]\ntype = "loud"\n')
    assert not daemon.reload()

    assert daemon.mixer is old
    assert "Keeping the current configuration" in caplog.text
    assert notifications[-1] == ("READY=1", "STATUS=Configuration has errors, see the log")


async def test_a_reload_request_tells_whether_the_daemon_runs_the_file(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, notifications: Notifications
) -> None:
    daemon = make(config_path, surface, backend)
    file = str(config_path)
    # the file it runs: not loaded again
    old = daemon.mixer
    assert daemon.on_request(object(), Reload()) == Reply(
        "reload", True, "running", data={"file": file, "hash": text_hash(SPEAKER)}
    )
    assert daemon.mixer is old

    broken = '[channel.x]\ntype = "loud"\n'
    config_path.write_text(broken)
    reply = daemon.on_request(object(), Reload())
    assert reply is not None
    assert not reply.ok
    assert "channel.x" in reply.message
    snapshot = daemon.snapshot()
    assert (snapshot.config_file, snapshot.file_rejected, snapshot.file_error) == (
        file,
        text_hash(broken),
        reply.message,
    )

    fixed = SPEAKER.replace('"Speaker"', '"Desk"')
    config_path.write_text(fixed)
    assert daemon.on_request(object(), Reload()) == Reply(
        "reload", True, "loaded", data={"file": file, "hash": text_hash(fixed)}
    )
    assert daemon.snapshot().file_rejected is None
    assert daemon.file_config == parse_config(fixed)
    daemon.mixer.close()
    daemon.stop()
    await settle()


async def test_a_configuration_other_users_can_change_is_reported_and_the_current_one_kept(
    config_path: Path,
    surface: RecordingSurface,
    backend: FakeBackend,
    notifications: Notifications,
    caplog: pytest.LogCaptureFixture,
) -> None:
    daemon = make(config_path, surface, backend)
    old = daemon.mixer

    config_path.chmod(0o666)
    assert not daemon.reload()

    assert daemon.mixer is old
    assert f"Keeping the current configuration: other users can change {config_path.resolve()}" in caplog.text
    assert notifications[-1] == ("READY=1", "STATUS=Configuration has errors, see the log")


async def test_the_options_of_the_device_apply_with_a_reload(
    config_path: Path,
    surface: RecordingSurface,
    backend: FakeBackend,
    notifications: Notifications,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config_path.write_text("[device]\ntouchless_faders = [1, 8]\n" + SPEAKER)
    daemon = make(config_path, surface, backend)
    assert surface.touchless == {0, 7}

    # the faders without a touch sensor change with a reload
    config_path.write_text("[device]\ntouchless_faders = [2]\n" + SPEAKER)
    assert daemon.reload()
    assert surface.touchless == {1}
    # those whose sensor works, and whether the daemon finds the broken ones
    config_path.write_text("[device]\nauto_touchless = false\ntouch_faders = [3]\n" + SPEAKER)
    assert daemon.reload()
    assert (surface.auto_touchless, surface.touch_faders) == (False, {2})
    # every fader, without the need of a touch
    config_path.write_text("[device]\ntouch_required = false\ntouchless_faders = [2]\n" + SPEAKER)
    assert daemon.reload()
    assert surface.touchless == set(range(8))
    # how fast the faders glide
    assert surface.motion == FaderMotion(0.1, 0.3)
    config_path.write_text("[faders]\nglide = 250\nslow_glide = 600\n" + SPEAKER)
    assert daemon.reload()
    assert surface.motion == FaderMotion(0.25, 0.6)
    config_path.write_text("[device]\ntouch_required = false\ntouchless_faders = [2]\n" + SPEAKER)
    assert daemon.reload()
    # the sequences too
    config_path.write_text(
        '[device]\nstartup = "show"\nstartup_show_fader = 80\nshutdown = "curtain"\nshutdown_curtain_delay = 120\n'
        + SPEAKER
    )
    assert daemon.reload()
    assert surface.startup == Pace("show", delay=0.06, step=0.03, fader=0.8)
    assert surface.shutdown == Pace("curtain", delay=0.12, step=0, fader=0)
    assert "restart the daemon" not in caplog.text

    # another device too: the surface lets go of the one it has and connects to that one
    config_path.write_text('[device]\nname = "X-Touch"\n' + SPEAKER)
    assert daemon.reload()
    await settle()
    assert surface.device_name == "X-Touch"
    config_path.write_text("[device]\nvirtual = true\n" + SPEAKER)
    assert daemon.reload()
    await settle()
    assert isinstance(surface.port, SocketPort)

    assert surface.touchless == frozenset()
    assert (surface.startup.sequence, surface.shutdown.sequence) == ("sweep", "sweep")
    daemon.mixer.close()
    await settle()


async def test_the_streams_hidden_change_with_a_reload_and_the_mixer_is_told(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, notifications: Notifications
) -> None:
    config_path.write_text('[behavior]\nhide_streams = "none"\n' + SPEAKER)
    daemon = make(config_path, surface, backend)
    assert backend.hide_streams == "none"

    config_path.write_text('[behavior]\nhide_streams = "virtual"\n' + SPEAKER)
    assert daemon.reload()
    assert backend.hide_streams == "virtual"
    assert daemon.snapshot().hide_streams == "virtual"
    daemon.mixer.close()
    await settle()


async def test_the_volume_of_new_applications_goes_to_wireplumber_with_a_reload(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, notifications: Notifications
) -> None:
    runs: list[list[str]] = []

    async def wpctl(argv: Sequence[str]) -> None:
        runs.append(list(argv))

    daemon = Daemon(
        parse_config(config_path.read_text()),
        backend,
        surface,
        config_path,
        capture_command=QUIET,
        default_volume=DefaultVolume(Tasks(), wpctl),
    )
    config_path.write_text("[behavior]\nnew_app_volume = 50\n" + SPEAKER)
    assert daemon.reload()
    await settle()

    assert [run[-1] for run in runs] == ["0.125000"]
    daemon.mixer.close()
    await settle()


async def test_events_of_the_surface_go_to_the_current_mixer(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, notifications: Notifications
) -> None:
    from xtouch_daemon.hardware.protocol import Button, ButtonPressed

    daemon = make(config_path, surface, backend)
    daemon.reload()
    daemon.mixer.on_state(STATE)
    daemon.step()

    surface.on_event(ButtonPressed(0, Button.MUTE, True))
    await settle()

    assert backend.calls[-1][0] == "set_device_mute"
    daemon.mixer.close()


async def test_a_daemon_without_surface_makes_one_for_the_configured_device(backend: FakeBackend) -> None:
    daemon = Daemon(parse_config('[device]\nname = "X-Touch"\n'), backend)

    assert daemon.surface.device_name == "X-Touch"
    logging.getLogger().debug("no tasks were started")


class StreamingBackend(FakeBackend):
    """A sound server that keeps reporting, as one does while something plays."""

    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        while True:
            on_state(STATE)
            await asyncio.sleep(0.001)


async def test_nothing_shows_on_the_surface_after_it_was_turned_dark(
    config_path: Path, surface: RecordingSurface, notifications: Notifications
) -> None:
    daemon = make(config_path, surface, StreamingBackend())
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])
    await surface.settled()

    daemon.stop()
    # a hand on the device while it stops changes nothing
    surface.on_event(protocol.ButtonPressed(0, Button.MUTE, True))
    await task

    dark = protocol.lcd_text(0, 0, "")
    after = surface.sent[surface.sent.index(dark) :]
    blank_texts = {protocol.lcd_text(strip, line, "") for strip in range(protocol.STRIPS) for line in (0, 1)}
    for message in after:
        if message.startswith(protocol.SYSEX_HEADER + b"\x12"):
            assert message in blank_texts
        if message.startswith(protocol.SYSEX_HEADER + b"\x72"):
            assert message == protocol.lcd_colors([Color.BLACK] * protocol.STRIPS)
    # after the dark point the faders only go down
    faders = [m[1] | m[2] << 7 for m in after if m[0] == 0xE0]
    assert faders == sorted(faders, reverse=True)
    for strip in surface.strips:
        assert strip.color == Color.BLACK
        assert strip.text == ["", ""]
        assert all(led == Led.OFF for led in strip.leds.values())
    assert surface.faders(0)[-1] == 0


async def test_the_media_players_follow_while_the_daemon_runs_and_go_to_every_mixer(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend
) -> None:
    class Players:
        players = ()
        running = asyncio.Event()

        async def run(self) -> None:
            self.running.set()
            await asyncio.Event().wait()

    players = Players()
    daemon = Daemon(
        parse_config(config_path.read_text()),
        backend,
        surface,
        config_path,
        capture_command=QUIET,
        players=players,  # type: ignore[arg-type]
    )
    assert daemon.mixer.channels["speaker"].env.players is players
    task = asyncio.create_task(daemon.run())
    await asyncio.wait_for(players.running.wait(), 1)
    assert daemon.reload()
    assert daemon.mixer.channels["speaker"].env.players is players
    daemon.stop()
    await task


async def test_the_live_view_shows_the_shutdown_sequence_and_ends_after_it(
    config_path: Path, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(surface_module, "SCAN_INTERVAL", 0.01)
    port = MemoryPort()
    socket = socket_dir / "live.sock"
    config = parse_config(config_path.read_text())
    daemon = Daemon(
        config, FakeBackend((STATE,)), Surface(port=port), config_path, capture_command=QUIET, live_socket=socket
    )
    task = asyncio.create_task(daemon.run())
    await until(lambda: port.device.text(0)[0].strip() == "Speaker")
    await daemon.surface.settled()
    reader, writer = await asyncio.open_unix_connection(socket)
    snapshots: list[Snapshot] = []

    async def read() -> None:
        while line := await reader.readline():
            if (snapshot := decode(line)) is not None:
                snapshots.append(snapshot)

    reading = asyncio.create_task(read())
    await until(lambda: snapshots)

    daemon.stop()
    await task
    # the connection ends with the daemon
    await asyncio.wait_for(reading, 1)
    writer.close()

    # the GUI saw the strip go dark and its fader go down while the device was still there
    dark = next(snapshot for snapshot in snapshots if snapshot.strips[0].text == ("", ""))
    assert dark.device
    assert snapshots[-1].strips[0].fader == 0.0
    assert not socket.exists()


async def test_the_daemon_tells_when_the_device_is_plugged_in_while_it_drives_the_virtual_one(
    config_path: Path,
    surface: RecordingSurface,
    notifications: Notifications,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(daemon_module, "DEVICE_CHECK", 0.05)
    plugged = [False]
    monkeypatch.setattr(AlsaPort, "present", lambda self: plugged[0])
    daemon = make(config_path, surface, FakeBackend((STATE,)))
    task = asyncio.create_task(daemon.run())
    await until(lambda: surface.strips[0].text[0] == "Speaker")
    # the device itself: plugged in, but nothing to switch to
    plugged[0] = True
    await asyncio.sleep(0.2)
    assert not daemon.snapshot().device_plugged
    plugged[0] = False
    config_path.write_text("[device]\nvirtual = true\n" + SPEAKER)
    assert daemon.reload()
    await until(lambda: isinstance(surface.port, SocketPort))
    await asyncio.sleep(0.2)
    assert not daemon.snapshot().device_plugged

    plugged[0] = True
    await until(lambda: daemon.snapshot().device_plugged)
    assert "X-Touch-Ext is plugged in; the daemon drives the virtual device" in caplog.text
    # switched to the device: it is no news anymore
    config_path.write_text(SPEAKER)
    assert daemon.reload()
    await until(lambda: not daemon.snapshot().device_plugged)
    daemon.stop()
    await task
