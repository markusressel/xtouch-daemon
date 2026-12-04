"""
The splash screen from the side of the GUI, and the times of its start.
"""

import subprocess

import pytest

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
