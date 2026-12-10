"""What the daemon tells Prometheus (`daemon/metrics.py`)."""

from pathlib import Path

from prometheus_client.exposition import generate_latest

from tests.support.audio import FakeBackend
from tests.support.daemon import SPEAKER, STATE, make
from tests.support.hardware import RecordingSurface
from tests.support.tasks import settle
from xtouch_daemon.daemon.metrics import readings
from xtouch_daemon.metrics import MetricsServer


async def test_the_metrics_tell_what_the_daemon_knows_and_counted(
    config_path: Path, surface: RecordingSurface, backend: FakeBackend
) -> None:
    daemon = make(config_path, surface, backend)
    daemon.mixer.on_state(STATE)
    # Mute of strip 2 pressed and let go, the encoder of strip 1 turned 3 steps to the left
    surface._on_data(bytes([0x90, 0x11, 0x7F, 0x90, 0x11, 0x00, 0xB0, 0x10, 0x43]))
    config_path.write_text(SPEAKER)
    assert daemon.reload()

    text = generate_latest(MetricsServer(lambda: readings(daemon), process=False).registry).decode()

    assert 'xtouch_button_presses_total{button="mute",strip="2"} 1.0' in text
    assert 'xtouch_encoder_steps_total{strip="1"} 3.0' in text
    assert 'xtouch_reloads_total{result="ok"} 1.0' in text
    assert "xtouch_sound_server_connected 1.0" in text
    assert 'xtouch_mode{mode="default"} 1.0' in text
    assert 'xtouch_slot_channel{channel="speaker",member="",pool="",slot="1"} 1.0' in text
    daemon.mixer.close()
    daemon.stop()
    await settle()
