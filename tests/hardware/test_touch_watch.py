"""When the touch sensor of a fader seems broken: moves without a touch, in a row, far enough and alone."""

import pytest

from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.touch_watch import MIN_TRAVEL, SUSPECT_AFTER, TouchWatch

FAR = protocol.FADER_MAX * 0.3


def test_a_fader_is_suspect_after_moves_in_a_row_without_a_touch(caplog: pytest.LogCaptureFixture) -> None:
    watch = TouchWatch()
    for move in range(SUSPECT_AFTER - 1):
        watch.moved(2, FAR, 10.0 * move)
    assert watch.suspects == frozenset()

    watch.moved(2, FAR, 100.0)
    assert watch.suspects == {2}
    assert "Fader 3 moved 3 times without reporting a touch" in caplog.text

    # a touch: the sensor works
    watch.touched(2)
    assert watch.suspects == frozenset()


def test_a_touch_in_between_starts_the_count_again() -> None:
    watch = TouchWatch()
    watch.moved(0, FAR, 0.0)
    watch.moved(0, FAR, 10.0)
    watch.touched(0)
    watch.moved(0, FAR, 20.0)
    watch.moved(0, FAR, 30.0)
    assert watch.suspects == frozenset()


def test_bumps_and_moves_of_many_faders_at_once_do_not_count() -> None:
    watch = TouchWatch()
    for move in range(SUSPECT_AFTER):
        at = 10.0 * move
        # a bump of fader 1
        watch.moved(0, MIN_TRAVEL / 2, at)
        # the device moves faders 2 to 4 by itself
        for index in (1, 2, 3):
            watch.moved(index, FAR, at + index * 0.1)
    assert watch.suspects == frozenset()

    # two at once may be two hands: they count
    watch = TouchWatch()
    for move in range(SUSPECT_AFTER):
        watch.moved(4, FAR, 10.0 * move)
        watch.moved(5, FAR, 10.0 * move)
    assert watch.suspects == {4, 5}
