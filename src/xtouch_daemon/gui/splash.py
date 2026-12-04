"""
The splash screen of the GUI: a picture with the name and the version, from the start of `gui` until the window draws
its first frame. On a cold start (after an install, with nothing of Qt in the cache of the disk) loading Qt and the
GUI's modules can take many seconds without anything on the screen.

So it is a process of its own, in Tk: Tk and its libraries are a fraction of Qt's, and the process starts before the
GUI imports anything of Qt. It has no border and no title (override-redirect), and stays up until its standard input
ends: `Splash.close()` closes it, and so does the end of the GUI, however it ends. Without Tk or without a display it
shows nothing; the GUI starts all the same.

This module imports nothing of Qt (nor Tk, except in the process of the splash screen).

    python -m xtouch_daemon.gui.splash VERSION
"""

import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

IMAGE = Path(__file__).with_name("splash.png")
"""The picture, made by `scripts/splash.py`."""
SIZE = (600, 340)
"""The size of the picture, in pixels."""
VERSION_AT = (36, 226)
"""Where the version goes on the picture: the top left of its text."""
CLOSE_TIMEOUT = 2.0
"""Seconds the splash screen may take to end after its input ended, before it is killed."""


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
                [sys.executable, "-I", "-m", __name__, version],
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


type Area = tuple[int, int, int, int]
"""A rectangle of the screen: x, y, width, height."""

FONTS = ("Noto Sans", "DejaVu Sans", "Liberation Sans")
"""The fonts of the version, the first one there is: the picture's name is in a font like them."""


def place(size: tuple[int, int], monitors: list[tuple[Area, bool]], pointer: tuple[int, int], screen: Area) -> Area:
    """
    Where the splash screen goes: in the middle of the monitor under the pointer (where the user started the GUI), else
    of the primary one; of the whole `screen` without monitors. `monitors` are their areas and whether each is primary.
    """
    px, py = pointer
    under = [area for area, _ in monitors if area[0] <= px < area[0] + area[2] and area[1] <= py < area[1] + area[3]]
    primary = [area for area, is_primary in monitors if is_primary]
    x, y, width, height = (under or primary or [screen])[0]
    return x + (width - size[0]) // 2, y + (height - size[1]) // 2, *size


def monitors() -> list[tuple[Area, bool]]:
    """The monitors of the X display (XRandR, through ctypes: no package for it), none where that fails."""
    import ctypes

    class Monitor(ctypes.Structure):
        _fields_ = [
            ("name", ctypes.c_ulong),
            ("primary", ctypes.c_int),
            ("automatic", ctypes.c_int),
            ("noutput", ctypes.c_int),
            ("x", ctypes.c_int),
            ("y", ctypes.c_int),
            ("width", ctypes.c_int),
            ("height", ctypes.c_int),
            ("mwidth", ctypes.c_int),
            ("mheight", ctypes.c_int),
            ("outputs", ctypes.c_void_p),
        ]

    try:
        x11 = ctypes.CDLL("libX11.so.6")
        xrandr = ctypes.CDLL("libXrandr.so.2")
    except OSError:
        return []
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xrandr.XRRGetMonitors.restype = ctypes.POINTER(Monitor)
    xrandr.XRRGetMonitors.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    xrandr.XRRFreeMonitors.argtypes = [ctypes.POINTER(Monitor)]
    display = x11.XOpenDisplay(None)
    if not display:
        return []
    try:
        count = ctypes.c_int()
        found = xrandr.XRRGetMonitors(display, x11.XDefaultRootWindow(display), 1, ctypes.byref(count))
        if not found:
            return []
        try:
            return [
                ((each.x, each.y, each.width, each.height), bool(each.primary))
                for each in (found[index] for index in range(count.value))
            ]
        finally:
            xrandr.XRRFreeMonitors(found)
    finally:
        x11.XCloseDisplay(display)


def main(argv: list[str]) -> None:
    """The process of the splash screen: shows it until its standard input ends."""
    try:
        import tkinter
        import tkinter.font
    except ImportError:
        return
    try:
        root = tkinter.Tk(className="xtouch-daemon-gui")
    except tkinter.TclError:
        # no display
        return
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    width, height = SIZE
    picture = tkinter.PhotoImage(master=root, file=str(IMAGE))
    canvas = tkinter.Canvas(root, width=width, height=height, highlightthickness=0, borderwidth=0)
    canvas.create_image(0, 0, anchor="nw", image=picture)
    if argv:
        families = set(tkinter.font.families(root))
        family = next((font for font in FONTS if font in families), "TkDefaultFont")
        canvas.create_text(*VERSION_AT, anchor="nw", text=f"Version {argv[0]}", fill="#9aa3ae", font=(family, -13))
    canvas.pack()
    screen = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
    x, y, _, _ = place(SIZE, monitors(), root.winfo_pointerxy(), screen)
    root.geometry(f"{width}x{height}+{x}+{y}")

    def read(_file: object, _mask: int) -> None:
        if not os.read(sys.stdin.fileno(), 4096):
            root.destroy()

    root.tk.createfilehandler(sys.stdin, tkinter.READABLE, read)
    root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1:])
