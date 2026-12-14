"""
The daemon with Home Assistant: the MQTT bridge across reloads.
"""

import asyncio
import tempfile
from pathlib import Path

from tests.support.audio import FakeBackend
from tests.support.daemon import HOME_ASSISTANT, QUIET, STATE, Notifications, make_with_mqtt
from tests.support.hardware import RecordingSurface
from tests.support.mqtt import FakeBroker
from tests.support.waiting import until
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.daemon.lifecycle import Daemon
from xtouch_daemon.hardware.protocol import Color
from xtouch_daemon.live.codec import decode
from xtouch_daemon.live.messages import (
    Reply,
    SetSleep,
    fingerprint,
)
from xtouch_daemon.mqtt import MqttBridge


async def test_home_assistant_strips_follow_the_broker(
    config_path: Path,
    surface: RecordingSurface,
    backend: FakeBackend,
    broker: FakeBroker,
    notifications: Notifications,
) -> None:
    config_path.write_text(HOME_ASSISTANT)
    daemon = make_with_mqtt(config_path, surface, backend, broker)
    assert daemon.bridge is not None

    task = asyncio.create_task(daemon.run())
    await until(
        lambda: "STATUS=waiting for X-Touch-Ext, waiting for the sound server, MQTT connected" in notifications.states()
    )
    # the slots show once the sound server tells what plays
    assert backend.on_state is not None
    backend.on_state(STATE)
    await until(lambda: surface.strips[0].text == ["Lights", ""])

    # the device comes and goes: Home Assistant shows the entities as available or not
    surface.on_connection(True)
    await until(lambda: broker.retained.get("xtouch-daemon/xtouch/availability") == "online")
    surface.on_connection(False)
    await until(lambda: broker.retained.get("xtouch-daemon/xtouch/availability") == "offline")
    surface.on_connection(True)
    await until(lambda: broker.retained.get("xtouch-daemon/xtouch/availability") == "online")

    daemon.stop()
    await task

    # stopping marks them unavailable right away
    assert broker.retained["xtouch-daemon/xtouch/availability"] == "offline"


async def test_the_live_view_shows_what_the_daemon_does(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, broker: FakeBroker
) -> None:
    config_path.write_text(HOME_ASSISTANT)
    config = parse_config(HOME_ASSISTANT)
    assert config.mqtt is not None
    with tempfile.TemporaryDirectory(prefix="xtd-") as directory:
        socket = Path(directory) / "live.sock"
        daemon = Daemon(
            config,
            backend,
            surface,
            config_path,
            capture_command=QUIET,
            bridge=MqttBridge(config.mqtt, client_factory=broker.client),
            live_socket=socket,
        )
        task = asyncio.create_task(daemon.run())
        await until(lambda: backend.on_state is not None)
        assert backend.on_state is not None
        backend.on_state(STATE)
        await until(lambda: surface.strips[0].text == ["Lights", ""] and daemon.bridge and daemon.bridge.connected)
        await until(socket.exists)

        reader, writer = await asyncio.open_unix_connection(socket)
        snapshot = decode(await reader.readline())
        assert snapshot is not None
        assert snapshot.config == fingerprint(config)
        assert (snapshot.device, snapshot.sound_server, snapshot.mqtt) == (False, True, True)
        state = snapshot.mqtt_state
        assert state is not None
        assert (state.broker, state.username, state.connected, state.error, state.entities) == (
            "broker:1883",
            None,
            True,
            None,
            22,
        )
        assert snapshot.strips[0].text == ("Lights", "")  # centered: the odd space goes right

        daemon.stop()
        await task
        # it is gone with the daemon
        assert not socket.exists()
        writer.close()


async def test_a_reload_gives_the_bridge_the_new_strips(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, broker: FakeBroker, notifications: Notifications
) -> None:
    config_path.write_text(HOME_ASSISTANT)
    daemon = make_with_mqtt(config_path, surface, backend, broker)
    task = asyncio.create_task(daemon.run())
    await until(lambda: backend.on_state is not None)
    assert backend.on_state is not None
    backend.on_state(STATE)
    await until(lambda: surface.strips[0].text == ["Lights", ""])

    config_path.write_text(HOME_ASSISTANT.replace("lights", "desk"))
    assert daemon.reload()
    await until(lambda: "homeassistant/number/xtouch/desk_fader/config" in broker.retained)
    daemon.stop()
    await task

    assert "homeassistant/number/xtouch/lights_fader/config" not in broker.retained


BOUND = """
[channel.speakers]
type = "output"
device = "speaker"
label = "Speaker"
color = "homeassistant"
lcd = "homeassistant"
fader = { set = "true {value}", min = 0.1, max = 1.0 }

[slots]
1 = "speakers"

[mqtt]
host = "broker"
"""


async def test_the_bound_parts_of_an_audio_channel_are_entities_across_reloads(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, broker: FakeBroker
) -> None:
    config_path.write_text(BOUND)
    daemon = make_with_mqtt(config_path, surface, backend, broker)
    task = asyncio.create_task(daemon.run())
    await until(lambda: backend.on_state is not None)
    assert backend.on_state is not None
    backend.on_state(STATE)
    await until(lambda: "homeassistant/number/xtouch/speakers_fader/config" in broker.retained)
    assert "homeassistant/select/xtouch/speakers_color/config" in broker.retained
    assert "homeassistant/text/xtouch/speakers_bottom/config" in broker.retained
    broker.publish("homeassistant/select/xtouch/speakers_color/set", "red")
    broker.publish("homeassistant/text/xtouch/speakers_bottom/set", "Hi")
    await until(lambda: surface.strips[0].text == ["Speaker", "Hi"])
    await until(lambda: surface.strips[0].color == Color.RED)

    # without the bindings, the entities go and the strip is what its type is
    config_path.write_text(BOUND.replace('color = "homeassistant"\nlcd = "homeassistant"\n', ""))
    assert daemon.reload()
    await until(lambda: "homeassistant/select/xtouch/speakers_color/config" not in broker.retained)
    await until(lambda: surface.strips[0].text == ["Speaker", "50%"])
    # back to the configured color (white)
    assert surface.strips[0].color == Color.WHITE
    assert "homeassistant/number/xtouch/speakers_fader/config" in broker.retained
    daemon.stop()
    await task


async def test_sleep_follows_its_switch_in_home_assistant_and_tells_it(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend, broker: FakeBroker
) -> None:
    config_path.write_text(HOME_ASSISTANT)
    daemon = make_with_mqtt(config_path, surface, backend, broker)
    switch = daemon.sleep_switch
    assert switch is not None
    assert switch.entity_id == "switch.xtouch_sleep"
    task = asyncio.create_task(daemon.run())
    await until(lambda: backend.on_state is not None and daemon.bridge is not None and daemon.bridge.ready)

    broker.publish(switch.command_topic, "ON")
    await until(lambda: surface.sleep.asleep)
    assert daemon.snapshot().asleep

    # woken by the live view (`xtouch-daemon sleep off`, the GUI): Home Assistant hears of it
    assert daemon.on_request(object(), SetSleep(False)) == Reply("sleep", True, "off")
    await until(lambda: broker.retained.get(switch.state_topic) == "OFF")
    assert daemon.on_request(object(), SetSleep(None)) == Reply("sleep", True, "on")
    await until(lambda: broker.retained.get(switch.state_topic) == "ON")
    assert surface.sleep.asleep

    daemon.stop()
    await task
