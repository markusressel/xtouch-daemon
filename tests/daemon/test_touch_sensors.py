"""What was learned about the touch sensors is kept across restarts."""

from pathlib import Path

import pytest

from xtouch_daemon.daemon import touch_sensors
from xtouch_daemon.hardware.touch_watch import TouchWatch


def test_the_records_are_kept_and_a_marked_fader_is_marked_after_a_restart(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "state" / touch_sensors.TOUCH_SENSORS_FILE_NAME
    watch = TouchWatch("X-Touch-Ext")
    touch_sensors.keep(watch, path)
    for _ in range(3):
        watch.observe(6, "stuck")
    assert watch.marked == {6}

    restarted = TouchWatch("X-Touch-Ext")
    touch_sensors.keep(restarted, path)
    assert restarted.marked == {6}

    # a broken file: it learns anew
    path.write_text("{")
    fresh = TouchWatch("X-Touch-Ext")
    touch_sensors.keep(fresh, path)
    assert fresh.marked == frozenset()
    assert "Can't read what was learned about the touch sensors" in caplog.text
