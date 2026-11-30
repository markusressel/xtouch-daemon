from datetime import datetime

from xtouch_daemon.gui.domain.log import line, severity, shown
from xtouch_daemon.live.messages import LogEntry


def entry(seq: int, level: str = "INFO", message: str = "anything") -> LogEntry:
    return LogEntry(seq, datetime(2026, 11, 19, 12, 30, 1).timestamp(), level, "xtouch_daemon.mqtt", message)


def test_a_record_reads_as_in_the_terminal():
    assert line(entry(1, "WARNING", "Lost the broker")) == "12:30:01 WARNING xtouch_daemon.mqtt: Lost the broker"
    assert line(entry(1, "INFO", "Up")) == "12:30:01 INFO    xtouch_daemon.mqtt: Up"


def test_the_level_picked_shows_its_records_and_those_above():
    assert shown(entry(1, "ERROR"), "WARNING")
    assert shown(entry(1, "WARNING"), "WARNING")
    assert not shown(entry(1, "INFO"), "WARNING")
    assert shown(entry(1, "CRITICAL"), "ERROR")
    # a level of its own counts as INFO
    assert severity("NOTICE") == severity("INFO")
    assert shown(entry(1, "NOTICE"), "INFO")
    assert not shown(entry(1, "NOTICE"), "WARNING")
