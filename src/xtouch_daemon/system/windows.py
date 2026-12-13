"""
The windows on the screens, on X11: the processes of the windows you can see now (`VisibleWindows`), for
`keep_while_visible` of channels. A window counts while the X server shows it (its map state is viewable: window
managers unmap the windows of the workspaces and desktops that are not shown) and the window manager doesn't call it
hidden (minimized, `_NET_WM_STATE_HIDDEN`). A window behind another one on a shown workspace counts too. Through libX11
with ctypes, like `focus`; without libX11 or a display (Wayland, a server) it tells nothing.
"""

import asyncio
import ctypes
import ctypes.util
import logging
import os
from collections.abc import Callable

from xtouch_daemon.system.focus import _Event, close_display, lost, open_display

_LOGGER = logging.getLogger(__name__)

_SUBSTRUCTURE_NOTIFY_MASK = 1 << 19
_PROPERTY_CHANGE_MASK = 1 << 22
_ANY_PROPERTY_TYPE = 0
_IS_VIEWABLE = 2
SETTLE = 0.1
"""Seconds to wait after a change before the windows are read again: a workspace switch maps and unmaps many."""
MAX_WINDOWS = 4096


class _Attributes(ctypes.Structure):
    _fields_ = (
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("border_width", ctypes.c_int),
        ("depth", ctypes.c_int),
        ("visual", ctypes.c_void_p),
        ("root", ctypes.c_ulong),
        ("class_", ctypes.c_int),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int),
        ("map_state", ctypes.c_int),
        ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("screen", ctypes.c_void_p),
    )


class VisibleWindows:  # pragma: no cover - needs an X server
    """Tells `on_change` the processes of the windows you can see, whenever they change."""

    def __init__(self, on_change: Callable[[frozenset[int]], None]):
        self.on_change = on_change
        self.pids: frozenset[int] = frozenset()
        self._x: ctypes.CDLL | None = None
        self._display: int | None = None
        self._fd: int | None = None
        self._pending: asyncio.TimerHandle | None = None

    def start(self) -> bool:
        """Watches the windows; False where it can't (no X11)."""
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
        x.XGetWindowAttributes.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_Attributes))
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
        display = open_display(x)
        if not display:
            return False
        self._x, self._display = x, display
        self._root = x.XDefaultRootWindow(display)
        self._clients = x.XInternAtom(display, b"_NET_CLIENT_LIST", 0)
        self._state = x.XInternAtom(display, b"_NET_WM_STATE", 0)
        self._hidden = x.XInternAtom(display, b"_NET_WM_STATE_HIDDEN", 0)
        self._wm_pid = x.XInternAtom(display, b"_NET_WM_PID", 0)
        # the frames of the windows come and go as children of the root window; the window manager's lists change
        x.XSelectInput(display, self._root, _SUBSTRUCTURE_NOTIFY_MASK | _PROPERTY_CHANGE_MASK)
        x.XFlush(display)
        fd: int = x.XConnectionNumber(display)
        self._fd = fd
        asyncio.get_running_loop().add_reader(fd, self._read)
        self._tell()
        return True

    def close(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        if self._x is None or self._display is None:
            return
        if self._fd is not None:
            asyncio.get_running_loop().remove_reader(self._fd)
        close_display(self._x, self._display)
        self._x = self._display = self._fd = None

    def _read(self) -> None:
        assert self._x is not None
        assert self._display is not None
        event = _Event()
        while self._x.XPending(self._display):
            self._x.XNextEvent(self._display, ctypes.byref(event))
        if lost(self._display):
            _LOGGER.info("The X server went away: no longer following the visible windows")
            self.close()
        elif self._pending is None:
            self._pending = asyncio.get_running_loop().call_later(SETTLE, self._tell)

    def _tell(self) -> None:
        self._pending = None
        if self._x is None:
            return
        pids = frozenset(
            pid
            for window in self._property(self._root, self._clients, MAX_WINDOWS)
            if self._shown(window) and (pid := next(iter(self._property(window, self._wm_pid, 1)), None)) is not None
        )
        if pids != self.pids:
            self.pids = pids
            _LOGGER.debug(f"Visible windows: processes {sorted(pids)}")
            self.on_change(pids)

    def _shown(self, window: int) -> bool:
        assert self._x is not None
        attributes = _Attributes()
        if not self._x.XGetWindowAttributes(self._display, window, ctypes.byref(attributes)):
            return False
        return attributes.map_state == _IS_VIEWABLE and self._hidden not in self._property(window, self._state, 32)

    def _property(self, window: int, atom: int, length: int) -> tuple[int, ...]:
        """The numbers of a property of the window (32 bits each), () without it."""
        assert self._x is not None
        kind, size, count, after = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong()
        data = ctypes.POINTER(ctypes.c_ulong)()
        status = self._x.XGetWindowProperty(
            self._display, window, atom, 0, length, 0, _ANY_PROPERTY_TYPE, kind, size, count, after, data
        )
        if status != 0 or not data:
            return ()
        try:
            return tuple(int(data[index]) for index in range(count.value)) if size.value == 32 else ()
        finally:
            self._x.XFree(data)
