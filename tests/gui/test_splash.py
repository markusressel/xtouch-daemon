"""
The splash screen of the GUI and the times of its start.
"""

import subprocess

import pytest

from xtouch_daemon.gui import splash
from xtouch_daemon.gui.splash import Splash, StartTimes, process_age


def test_the_times_of_the_start_add_up_to_when_the_window_showed() -> None:
    now = iter([10.0, 10.25, 11.0]).__next__
    times = StartTimes(0.5, clock=now)

    times.mark("the modules")
    times.mark("the window")

    assert times.parts == [("Python and the command line", 0.5), ("the modules", 0.25), ("the window", 0.75)]
    assert times.summary() == (
        "The window showed after 1.50 s: Python and the command line 0.50 s, the modules 0.25 s, the window 0.75 s"
    )


def test_this_process_started_a_moment_ago() -> None:
    assert 0 < process_age() < 24 * 3600


def test_the_splash_screen_ends_with_the_gui(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DISPLAY", ":0")
    popen = subprocess.Popen
    # `cat` ends with its input, as the splash screen does (which would show on the display)
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kwargs: popen(["cat"], **kwargs))
    shown = Splash.show("1.2.3")
    process = shown.process
    assert process is not None
    assert process.poll() is None

    shown.hide()
    shown.close()

    assert process.returncode == 0
    assert shown.process is None


def test_without_a_display_there_is_no_splash_screen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DISPLAY", raising=False)

    shown = Splash.show("1.2.3")

    assert shown.process is None
    shown.close()


LEFT = ((0, 0, 3840, 2160), False)
RIGHT = ((3840, 0, 3840, 2160), True)


@pytest.mark.parametrize(
    ("monitors", "pointer", "at"),
    [
        ([LEFT, RIGHT], (100, 100), (1620, 910)),
        ([LEFT, RIGHT], (5000, 100), (5460, 910)),
        # the pointer on none of them: the primary one
        ([LEFT, RIGHT], (9000, 100), (5460, 910)),
        # no monitors known: the middle of the whole screen
        ([], (100, 100), (3540, 910)),
    ],
)
def test_the_splash_screen_shows_on_the_monitor_under_the_pointer(
    monitors: list[tuple[splash.Area, bool]], pointer: tuple[int, int], at: tuple[int, int]
) -> None:
    assert splash.place((600, 340), monitors, pointer, (0, 0, 7680, 2160)) == (*at, 600, 340)
