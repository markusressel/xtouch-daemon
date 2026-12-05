"""
The splash screen from the side of the GUI, and the times of its start.
"""

import logging
import subprocess

import pytest

from xtouch_daemon.gui.splash import Splash, StartTimes, process_age, starting, step
from xtouch_daemon.gui.splash.screen import DOING_AFTER, Doing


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


def test_a_step_of_the_start_shows_while_it_runs_and_the_log_names_it_when_it_is_slow(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    now = iter([0.0, 1.0, 1.1, 1.2, 4.2]).__next__
    told: list[str] = []
    times = StartTimes(clock=now, tell=told.append)

    starting(times)
    try:
        with step("Building the window"), step("Reading the sound server"):
            pass
    finally:
        starting(None)
    with step("Opening the page"):
        # after the start: no step
        pass

    assert told == ["Building the window", "Reading the sound server", "Building the window", ""]
    assert "The start was slow: Building the window took 3.20 s" in caplog.text
    assert "Reading the sound server" not in caplog.text


def test_the_splash_screen_shows_a_step_once_it_lasts() -> None:
    doing = Doing()

    doing.read(b"Reading the sound", 10.0)
    assert doing.shown(12.0) == ""
    doing.read(b" server\nLooking for", 10.0)
    assert doing.shown(10.5) == ""
    assert doing.shown(10.0 + DOING_AFTER) == "Reading the sound server"

    doing.read(b" the daemon\n\n", 12.0)
    assert doing.shown(14.0) == ""
