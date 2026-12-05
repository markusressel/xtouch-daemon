"""
The window in focus, on X11: the process of the window the window manager calls active (`_NET_ACTIVE_WINDOW` of the
root window, its `_NET_WM_PID`), told whenever it changes. Through libX11 with ctypes, so it needs no module of its
own; without libX11 or a display (Wayland, a server) it tells nothing.
"""

import asyncio
import ctypes
import ctypes.util
import logging
import os
from collections.abc import Callable

_LOGGER = logging.getLogger(__name__)

_PROPERTY_CHANGE_MASK = 1 << 22
_PROPERTY_NOTIFY = 28
_ANY_PROPERTY_TYPE = 0


class _PropertyEvent(ctypes.Structure):
    _fields_ = (
        ("type", ctypes.c_int),
        ("serial", ctypes.c_ulong),
        ("send_event", ctypes.c_int),
        ("display", ctypes.c_void_p),
        ("window", ctypes.c_ulong),
        ("atom", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("state", ctypes.c_int),
    )


class _Event(ctypes.Union):
    _fields_ = (("type", ctypes.c_int), ("property", _PropertyEvent), ("pad", ctypes.c_long * 24))


_ERROR_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


@_ERROR_HANDLER
def _ignore_error(display: int, event: int) -> int:
    """An X error (e.g. a window closed while it is read): ignored. The default handler would end the daemon."""
    return 0


class FocusWatch:
    """Tells `on_focus` the process of the window in focus (None for none, or one that tells none) when it changes."""

    def __init__(self, on_focus: Callable[[int | None], None]):
        self.on_focus = on_focus
        self._x: ctypes.CDLL | None = None
        self._display: int | None = None
        self._fd: int | None = None
        self._pid: int | None = None

    def start(self) -> bool:
        """Watches the focus; False where it can't (no X11)."""
        if not os.environ.get("DISPLAY") or (library := ctypes.util.find_library("X11")) is None:
            return False
        x = ctypes.CDLL(library)
        x.XOpenDisplay.restype = ctypes.c_void_p
        x.XOpenDisplay.argtypes = (ctypes.c_char_p,)
        x.XDefaultRootWindow.restype = ctypes.c_ulong
        x.XDefaultRootWindow.argtypes = (ctypes.c_void_p,)
        x.XInternAtom.restype = ctypes.c_ulong
        x.XInternAtom.argtypes = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int)
        x.XSelectInput.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_long)
        x.XConnectionNumber.argtypes = (ctypes.c_void_p,)
        x.XPending.argtypes = (ctypes.c_void_p,)
        x.XNextEvent.argtypes = (ctypes.c_void_p, ctypes.POINTER(_Event))
        x.XFlush.argtypes = (ctypes.c_void_p,)
        x.XCloseDisplay.argtypes = (ctypes.c_void_p,)
        x.XFree.argtypes = (ctypes.c_void_p,)
        x.XGetWindowProperty.argtypes = (
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_ulong,
            ctypes.c_long,
            ctypes.c_long,
            ctypes.c_int,
            ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)),
        )
        x.XSetErrorHandler(_ignore_error)
        display = x.XOpenDisplay(None)
        if not display:
            return False
        self._x, self._display = x, display
        self._root = x.XDefaultRootWindow(display)
        self._active = x.XInternAtom(display, b"_NET_ACTIVE_WINDOW", 0)
        self._wm_pid = x.XInternAtom(display, b"_NET_WM_PID", 0)
        x.XSelectInput(display, self._root, _PROPERTY_CHANGE_MASK)
        x.XFlush(display)
        fd: int = x.XConnectionNumber(display)
        self._fd = fd
        asyncio.get_running_loop().add_reader(fd, self._read)
        self._tell()
        return True

    def close(self) -> None:
        if self._x is None or self._display is None:
            return
        if self._fd is not None:
            asyncio.get_running_loop().remove_reader(self._fd)
        self._x.XCloseDisplay(self._display)
        self._x = self._display = self._fd = None

    def _read(self) -> None:
        assert self._x is not None
        assert self._display is not None
        event = _Event()
        changed = False
        while self._x.XPending(self._display):
            self._x.XNextEvent(self._display, ctypes.byref(event))
            if event.type == _PROPERTY_NOTIFY and event.property.atom == self._active:
                changed = True
        if changed:
            self._tell()

    def _tell(self) -> None:
        window = self._property(self._root, self._active)
        pid = self._property(window, self._wm_pid) if window else None
        if pid != self._pid:
            self._pid = pid
            _LOGGER.debug(f"Focus: process {pid}")
            self.on_focus(pid)

    def _property(self, window: int, atom: int) -> int | None:
        """The first number of a property of the window, None without it."""
        assert self._x is not None
        kind, size, count, after = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong()
        data = ctypes.POINTER(ctypes.c_ulong)()
        status = self._x.XGetWindowProperty(
            self._display, window, atom, 0, 1, 0, _ANY_PROPERTY_TYPE, kind, size, count, after, data
        )
        if status != 0 or not data:
            return None
        try:
            return int(data[0]) if count.value and size.value == 32 else None
        finally:
            self._x.XFree(data)
