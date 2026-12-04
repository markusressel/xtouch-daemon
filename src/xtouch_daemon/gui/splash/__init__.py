"""
The splash screen of the GUI: the name and the version over the strips of the control surface, which play the startup
sequence `show`, from the start of `gui` until the window draws its first frame. On a cold start (after an install,
with nothing of Qt in the cache of the disk) loading Qt and the GUI's modules can take many seconds without anything
on the screen.

So it is a process of its own, in Tk (`screen`): Tk and its libraries are a fraction of Qt's, and the process starts
before the GUI imports anything of Qt. Here is the side of the GUI: `Splash` starts it and ends it, `StartTimes` logs
how long the start took. This package imports nothing of Qt, nor Tk.
"""

import os
import subprocess
import sys
import time
from collections.abc import Callable

CLOSE_TIMEOUT = 3.0
"""
Seconds the splash screen may take to end after its input ended, before it is killed: it plays `show` to its end
first (about 1.2 s).
"""


class Splash:
    """The process of the splash screen: `hide()` ends it, `close()` waits for it too (again: nothing)."""

    def __init__(self, process: subprocess.Popen[bytes] | None) -> None:
        self.process = process

    @classmethod
    def show(cls, version: str) -> Splash:
        """Starts the splash screen; one that can't start (no X display for Tk) is one that shows nothing."""
        if not os.environ.get("DISPLAY"):
            return cls(None)
        try:
            process = subprocess.Popen(
                [sys.executable, "-I", "-m", f"{__name__}.screen", version],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            return cls(None)
        return cls(process)

    def hide(self) -> None:
        """Ends the splash screen without waiting for it: it goes within milliseconds."""
        if self.process is not None and self.process.stdin is not None and not self.process.stdin.closed:
            self.process.stdin.close()

    def close(self) -> None:
        """Ends the splash screen and waits for its process."""
        self.hide()
        process, self.process = self.process, None
        if process is None:
            return
        try:
            process.wait(CLOSE_TIMEOUT)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def process_age() -> float:
    """Seconds since this process started, by the start time the kernel keeps (`/proc/self/stat`)."""
    with open("/proc/self/stat") as file:
        # after the name in parentheses, which may hold spaces: the start time is the 22nd field
        fields = file.read().rsplit(")", 1)[1].split()
    started = int(fields[19]) / os.sysconf("SC_CLK_TCK")
    return time.clock_gettime(time.CLOCK_BOOTTIME) - started


class StartTimes:
    """How long each part of the start of the GUI took, for one line of the log (`summary()`)."""

    def __init__(self, before: float = 0.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._last = self._clock()
        self.parts: list[tuple[str, float]] = []
        if before > 0:
            self.parts.append(("Python and the command line", before))

    def mark(self, part: str) -> None:
        """`part` ends now."""
        now = self._clock()
        self.parts.append((part, now - self._last))
        self._last = now

    def summary(self) -> str:
        total = sum(seconds for _, seconds in self.parts)
        parts = ", ".join(f"{part} {seconds:.2f} s" for part, seconds in self.parts)
        return f"The window showed after {total:.2f} s: {parts}"
