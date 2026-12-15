"""Which touch sensors fail: a record per fader, marked and trusted again by the share of failures in it."""

import logging

import pytest

from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.touch_watch import CROWD_WINDOW, MIN_TRAVEL, TouchWatch

FAR = protocol.FADER_MAX * 0.3


def miss(watch: TouchWatch, index: int, at: float) -> None:
    watch.moved(index, FAR, at)
    watch.settle(at + CROWD_WINDOW)


def test_a_fader_is_marked_after_a_few_misses_and_trusted_after_working_touches(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    watch = TouchWatch("X-Touch-Ext")
    marks: list[tuple[int, bool]] = []
    watch.on_mark = lambda index, marked: marks.append((index, marked))
    miss(watch, 2, 0.0)
    miss(watch, 2, 10.0)
    assert watch.marked == frozenset()

    miss(watch, 2, 20.0)
    assert watch.marked == {2}
    assert marks == [(2, True)]
    assert "Fader 3: its touch sensor fails (worked 2.2, missed a touch 2.7, stuck 0.0: 54% failures)" in caplog.text

    # it works again: it takes a few touches to be trusted
    for _ in range(5):
        watch.observe(2, "worked")
    assert watch.marked == {2}
    watch.observe(2, "worked")
    assert watch.marked == frozenset()
    assert marks == [(2, True), (2, False)]
    assert "Fader 3: its touch sensor works again" in caplog.text


def test_a_sensor_that_worked_long_keeps_its_trust_through_a_finger_that_rests() -> None:
    watch = TouchWatch()
    for _ in range(20):
        watch.observe(0, "worked")
    # a finger rests on it for half a minute
    for _ in range(3):
        watch.observe(0, "stuck")
    assert watch.marked == frozenset()

    # a new one that sticks is marked after as long
    for _ in range(3):
        watch.observe(1, "stuck")
    assert watch.marked == {1}


def test_bumps_and_moves_of_many_faders_at_once_do_not_count() -> None:
    watch = TouchWatch()
    for move in range(5):
        at = 10.0 * move
        # a bump of fader 1
        watch.moved(0, MIN_TRAVEL / 2, at)
        # the device moves faders 2 to 4 by itself
        for index in (1, 2, 3):
            watch.moved(index, FAR, at + index * 0.1)
        watch.settle(at + 2 * CROWD_WINDOW)
    assert watch.records == {}

    # two at once may be two hands: they count
    for move in range(3):
        watch.moved(4, FAR, 100.0 + 10 * move)
        watch.moved(5, FAR, 100.0 + 10 * move)
        watch.settle(100.0 + 10 * move + CROWD_WINDOW)
    assert watch.marked == {4, 5}


def test_the_records_are_kept_per_device() -> None:
    watch = TouchWatch("X-Touch-Ext")
    for at in range(3):
        miss(watch, 6, 10.0 * at)
    other = TouchWatch("X-Touch-Ext")
    other.restore(watch.export())
    assert other.marked == {6}
    assert other.records == watch.records

    # another device has its own
    other.device = "X-Touch"
    assert other.marked == frozenset()
    # what doesn't fit is left out
    other.restore({"X-Touch": {"1": {"worked": "a lot"}, "9": watch.export()["X-Touch-Ext"]["7"]}, "Y": []})
    assert other.records == {}
