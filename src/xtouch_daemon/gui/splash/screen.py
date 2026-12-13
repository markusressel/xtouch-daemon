"""
The process of the splash screen (see the package): a picture with the name, the version over it, and the eight strips
of the control surface, which play the startup sequence `show` as the GUI previews it (`gui.domain.sequences`), while
the line of colors under the name turns. It has no border and no title (override-redirect), and stays up until its
standard input ends, and at least until `show` is over. Each line of its input says what the start does now ("" for
nothing); it shows under the version once it lasts (`DOING_AFTER`), so a slow start says what it waits for. Without
Tk or without an X display it shows nothing.

The picture is in two files that `scripts/splash.py` makes: `base.png`, all that stays (the strips dark), and
`sprites.png`, the parts that change (`sprites()`). The geometry here is the one of both.

Only the standard library is imported before the picture shows: `show` comes in about 0.2 s later (it imports the
configuration, in a thread, while the window opens).

    python -m xtouch_daemon.gui.splash.screen VERSION
"""

import math
import os
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import tkinter

    from xtouch_daemon.live.messages import StripState

BASE = Path(__file__).with_name("base.png")
SPRITES = Path(__file__).with_name("sprites.png")
SIZE = (600, 340)
"""The size of the picture, in pixels."""
VERSION_AT = (36, 214)
"""Where the version goes: the top left of its text."""
DOING_AT = (36, 238)
"""Where what the start does now goes: the top left of its text, under the version."""
DOING_WIDTH = 270
"""Pixels the text of what the start does may take before it wraps: up to the strips."""
DOING_AFTER = 1.0
"""Seconds a step of the start lasts before the splash screen shows it: quick ones would only flicker."""

STRIPS = 8
STRIP_LEFT = 318
STRIP_TOP = 28
STRIP_WIDTH = 30
STRIP_GAP = 4
STRIP_HEIGHT = SIZE[1] - 2 * STRIP_TOP
KNOB = (15, 26)
"""The middle of the encoder, from the top left of its strip."""
RING_SIDE = 32
"""The square around the knob that holds the LEDs of its ring."""
RING_RADIUS = 12.5
RING_LEDS = 11
"""The LEDs of a ring, from the bottom left over the top to the bottom right; a 12th under the knob (the center)."""
LCD = (5, 50, 20, 18)
"""The LCD in its strip: x, y, width, height."""
GLOW = 7
"""How far the light of an LCD reaches around it."""
BUTTONS = ("rec", "solo", "mute", "select")
"""The buttons, top to bottom, as `StripState.leds` names them."""
BUTTON_TOP = 78
BUTTON_PITCH = 11
BUTTON_HEIGHT = 7
BUTTON_INSET = 7
SLOT_TOP = 128
SLOT_BOTTOM = STRIP_HEIGHT - 18
CAP = (22, 14)
LCD_SPRITES = ("white", "red", "green", "yellow", "blue", "magenta", "cyan")
"""The LCDs lit in each color; white plain (as in `show`), the others with text."""
RAINBOW = (35, 190, 247, 4)
"""The line of colors under the name, as wide as the name: x, y, width, height."""
RAINBOW_COLORS = ("cyan", "magenta", "yellow", "green")
RAINBOW_SPEED = 60
"""Pixels per second the colors of the line move by, to the right: around once in two seconds."""
GLEAM_WIDTH = 48
GLEAM_PERIOD = 1.2
"""
Seconds from one gleam to the next: a soft light that runs along the line from left to right, so it moves forward. A
line of colors that only moves looks the same both ways round.
"""
BACKGROUND = "#0e1013"
"""The color behind the picture, seen where X uncovers the window before Tk draws (while it opens or closes)."""
OPENING = 0.15
"""Seconds the splash screen takes to open, and as many to close."""
FRAME_MS = 16
"""Milliseconds from one frame to the next: about 60 a second."""
FONTS = ("Noto Sans", "DejaVu Sans", "Liberation Sans")
"""The fonts of the version, the first one there is: the name on the picture is in a font like them."""

type Area = tuple[int, int, int, int]
"""A rectangle: x, y, width, height."""


def strip_left(index: int) -> int:
    return STRIP_LEFT + index * (STRIP_WIDTH + STRIP_GAP)


def sprites() -> dict[str, Area]:
    """
    Where each part that changes is on `SPRITES`, by name: `lcd-<color>`, `ring-<n>` (n LEDs lit, 12: all with the
    center), `button-<name>` (lit), `cap` (of a fader), `rainbow` (the line of colors, two turns of it side by side)
    `gleam` (the light that runs along it) and `ends` (the picture around the line, which rounds its ends).
    """
    layout: dict[str, Area] = {}
    lcd_width, lcd_height = LCD[2] + 2 * GLOW, LCD[3] + 2 * GLOW
    for number, color in enumerate(LCD_SPRITES):
        layout[f"lcd-{color}"] = (number * lcd_width, 0, lcd_width, lcd_height)
    top = lcd_height
    for level in range(1, RING_LEDS + 2):
        layout[f"ring-{level}"] = ((level - 1) * RING_SIDE, top, RING_SIDE, RING_SIDE)
    top += RING_SIDE
    width = STRIP_WIDTH - 2 * BUTTON_INSET
    for number, button in enumerate(BUTTONS):
        layout[f"button-{button}"] = (number * width, top, width, BUTTON_HEIGHT)
    top += BUTTON_HEIGHT
    layout["cap"] = (0, top, *CAP)
    top += CAP[1]
    layout["rainbow"] = (0, top, 2 * RAINBOW[2], RAINBOW[3])
    top += RAINBOW[3]
    layout["gleam"] = (0, top, GLEAM_WIDTH, RAINBOW[3])
    layout["ends"] = (GLEAM_WIDTH, top, RAINBOW[2], RAINBOW[3])
    return layout


@dataclass(frozen=True)
class Look:
    """What a strip of the picture shows: the sprites of its LCD and ring (none: dark), its lit buttons, its fader."""

    lcd: str | None
    ring: str | None
    buttons: tuple[str, ...]
    fader: float


def look(state: StripState) -> Look:
    level = RING_LEDS + 1 if state.ring_center else state.ring
    return Look(
        None if state.color == "off" else f"lcd-{state.color}",
        f"ring-{level}" if level else None,
        tuple(button for button in BUTTONS if state.leds.get(button) == "on"),
        state.fader or 0.0,
    )


ENDS = (
    ("cyan", 0.55, 4, ""),
    ("magenta", 0.38, 7, ""),
    ("yellow", 0.72, 9, "mute"),
    ("green", 0.5, 6, ""),
    ("red", 0.62, 8, "rec"),
    ("blue", 0.3, 3, ""),
    ("magenta", 0.45, 6, "select"),
    ("cyan", 0.66, 9, "solo"),
)
"""What the strips show after `show`: the color of the LCD, the fader, the LEDs of the ring, the lit button."""


class Show:
    """`show` on the strips of the picture, at the pace of the defaults of `[device]`; imports the configuration."""

    def __init__(self) -> None:
        from dataclasses import replace

        from xtouch_daemon.config.sections import DeviceConfig
        from xtouch_daemon.gui.domain import sequences

        self._sequences = sequences
        self.pace = DeviceConfig(startup="show").pace(startup=True)
        self.duration = sequences.duration(self.pace, startup=True)
        self.strips = tuple(
            replace(
                sequences.DARK,
                color=color,
                text=("x", "x"),
                leds={button: "on" if button == lit else "off" for button in BUTTONS},
                ring=ring,
                ring_mode="wrap",
                fader=fader,
            )
            for color, fader, ring, lit in ENDS
        )

    def looks(self, time: float) -> list[Look]:
        """What the strips show `time` seconds into `show` (after it: how it ends)."""
        states = self._sequences.states_at(self.pace, True, min(time, self.duration), self.strips)
        return [look(state) for state in states]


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


class Picture:
    """The splash screen in Tk: the base, and the parts that change on a canvas over it."""

    def __init__(self, root: tkinter.Tk, version: str) -> None:
        import tkinter
        import tkinter.font

        self.root = root
        width, height = SIZE
        # dark where X shows the canvas before Tk drew on it (it grows while the window opens), like the picture's edges
        self.canvas = tkinter.Canvas(
            root, width=width, height=height, highlightthickness=0, borderwidth=0, background=BACKGROUND
        )
        self.base = tkinter.PhotoImage(master=root, file=str(BASE))
        self.sheet = tkinter.PhotoImage(master=root, file=str(SPRITES))
        self.layout = sprites()
        self.sprites = {
            name: self._cut(*area) for name, area in self.layout.items() if name not in ("rainbow", "gleam")
        }
        self.canvas.create_image(0, 0, anchor="nw", image=self.base)
        families = set(tkinter.font.families(root))
        family = next((font for font in FONTS if font in families), "TkDefaultFont")
        self.canvas.create_text(*VERSION_AT, anchor="nw", text=f"Version {version}", fill="#9aa3ae", font=(family, -13))
        self.doing = self.canvas.create_text(
            *DOING_AT, anchor="nw", text="", fill="#6b7480", font=(family, -12), width=DOING_WIDTH
        )
        self.shown_doing = ""
        _, _, rainbow_width, rainbow_height = RAINBOW
        self.rainbow = tkinter.PhotoImage(master=root, width=rainbow_width, height=rainbow_height)
        self.turn(0.0)
        self.canvas.create_image(RAINBOW[0], RAINBOW[1], anchor="nw", image=self.rainbow)
        self.canvas.create_image(RAINBOW[0], RAINBOW[1], anchor="nw", image=self.sprites["ends"])
        self.items: list[dict[str, int]] = []
        for index in range(STRIPS):
            left = strip_left(index)
            items = {
                "lcd": self._item(left + LCD[0] - GLOW, STRIP_TOP + LCD[1] - GLOW),
                "ring": self._item(left + KNOB[0] - RING_SIDE // 2, STRIP_TOP + KNOB[1] - RING_SIDE // 2),
                "cap": self._item(left + (STRIP_WIDTH - CAP[0]) // 2, 0, "cap"),
            }
            for number, button in enumerate(BUTTONS):
                top = STRIP_TOP + BUTTON_TOP + number * BUTTON_PITCH
                items[button] = self._item(left + BUTTON_INSET, top, f"button-{button}")
            self.items.append(items)
        self.shown: list[Look | None] = [None] * STRIPS
        # until `show` comes: dark, the faders at the bottom
        self.show([Look(None, None, (), 0.0)] * STRIPS)

    def tell(self, doing: str) -> None:
        """What the start does now, "" for nothing."""
        if doing != self.shown_doing:
            self.shown_doing = doing
            self.canvas.itemconfigure(self.doing, text=doing)

    def _cut(self, x: int, y: int, width: int, height: int) -> tkinter.PhotoImage:
        import tkinter

        part = tkinter.PhotoImage(master=self.root, width=width, height=height)
        part.tk.call(part, "copy", self.sheet, "-from", x, y, x + width, y + height)
        return part

    def _item(self, x: int, y: int, sprite: str | None = None) -> int:
        image = self.sprites[sprite] if sprite else ""
        return self.canvas.create_image(x, y, anchor="nw", image=image, state="hidden")

    def show(self, looks: list[Look]) -> None:
        """The strips as `looks` has them (only what changed is drawn again)."""
        for index, (items, new) in enumerate(zip(self.items, looks, strict=True)):
            if new == self.shown[index]:
                continue
            self.shown[index] = new
            for part, sprite in (("lcd", new.lcd), ("ring", new.ring)):
                if sprite is None:
                    self.canvas.itemconfigure(items[part], state="hidden")
                else:
                    self.canvas.itemconfigure(items[part], image=self.sprites[sprite], state="normal")
            for button in BUTTONS:
                self.canvas.itemconfigure(items[button], state="normal" if button in new.buttons else "hidden")
            left = strip_left(index) + (STRIP_WIDTH - CAP[0]) // 2
            middle = STRIP_TOP + SLOT_BOTTOM - new.fader * (SLOT_BOTTOM - SLOT_TOP)
            self.canvas.coords(items["cap"], left, round(middle - CAP[1] / 2))
            self.canvas.itemconfigure(items["cap"], state="normal")

    def turn(self, time: float) -> None:
        """The line of colors `time` seconds after the start: its colors moved to the right, and its gleam."""
        x, y, _, height = self.layout["rainbow"]
        width = RAINBOW[2]
        offset = -round(time * RAINBOW_SPEED) % width
        self.rainbow.tk.call(
            self.rainbow, "copy", self.sheet, "-from", x + offset, y, x + offset + width, y + height, "-to", 0, 0
        )
        # the gleam from just before the left end to just after the right one, clipped by the line
        gx, gy, gleam, _ = self.layout["gleam"]
        left = round((time % GLEAM_PERIOD) / GLEAM_PERIOD * (width + gleam)) - gleam
        cut = max(0, -left)
        shown = min(gleam, width - left) - cut
        if shown > 0:
            self.rainbow.tk.call(
                self.rainbow, "copy", self.sheet,
                "-from", gx + cut, gy, gx + cut + shown, gy + height,
                "-to", left + cut, 0,
                "-compositingrule", "overlay",
            )  # fmt: skip


class Doing:
    """What the start does now, from the lines of the input: shown once it lasts `DOING_AFTER`."""

    def __init__(self) -> None:
        self._rest = b""
        self._doing = ""
        self._since = 0.0

    def read(self, data: bytes, now: float) -> None:
        """Takes what came in at `now`: the last whole line is what the start does from now on."""
        *lines, self._rest = (self._rest + data).split(b"\n")
        if lines:
            doing = lines[-1].decode(errors="replace").strip()
            if doing != self._doing:
                self._doing, self._since = doing, now

    def shown(self, now: float) -> str:
        """What the splash screen shows at `now`: what the start does, if it lasts; "" for nothing."""
        return self._doing if now - self._since >= DOING_AFTER else ""


def unroll(area: Area, openness: float) -> tuple[Area, int]:
    """
    The splash screen `openness` (0..1) of the way between a line across the middle of `area` and all of it: where the
    window is, and how far up the picture moves in it (so its middle stays in the middle).
    """
    x, y, width, height = area
    shown = max(2, round(height * openness))
    top = (height - shown) // 2
    return (x, y + top, width, shown), top


def _ease(fraction: float) -> float:
    """0..1 to 0..1, slow at both ends (half a cosine)."""
    return (1 - math.cos(math.pi * max(0.0, min(1.0, fraction)))) / 2


def main(argv: list[str]) -> None:  # noqa: PLR0915  # builds the Tk window in one place
    """
    Shows the splash screen until its standard input ends, and at least until `show` is over. It opens from a line
    across the middle and closes back to one (`OPENING`): without a compositor (e.g. i3) a window can't fade; with one
    it fades as well.
    """
    try:
        import tkinter
    except ImportError:
        return
    try:
        root = tkinter.Tk(className="xtouch-daemon-gui")
    except tkinter.TclError:
        # no display
        return
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    # behind the picture while the window opens and closes: dark, as its edges are
    root.configure(background=BACKGROUND)
    picture = Picture(root, argv[0] if argv else "")
    screen = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
    area = place(SIZE, monitors(), root.winfo_pointerxy(), screen)
    shows: list[Show | None] = []

    def load() -> None:
        try:
            shows.append(Show())
        except Exception:  # noqa: BLE001  # a boundary: the splash screen stays without it
            # the picture stays as it is: still a splash screen
            shows.append(None)

    # the configuration is imported while the window opens
    threading.Thread(target=load, name="show", daemon=True).start()
    opened = time.monotonic()
    started: float | None = None
    closing: float | None = None
    ended = False
    shown_open = -1.0
    doing = Doing()

    def read(_file: object, _mask: int) -> None:
        nonlocal ended
        data = os.read(sys.stdin.fileno(), 4096)
        if not data:
            root.tk.deletefilehandler(sys.stdin)
            ended = True
            return
        doing.read(data, time.monotonic())

    def frame() -> None:
        nonlocal started, closing, shown_open
        now = time.monotonic()
        show = shows[0] if shows else None
        if shows and started is None:
            started = now
        since = 0.0 if started is None else now - started
        over = bool(shows) and (show is None or since >= show.duration)
        if ended and over and closing is None:
            closing = now
        if closing is None:
            openness = _ease((now - opened) / OPENING)
        else:
            openness = 1 - _ease((now - closing) / OPENING)
            if openness <= 0:
                root.destroy()
                return
        if openness != shown_open:
            shown_open = openness
            (x, y, width, height), top = unroll(area, openness)
            root.geometry(f"{width}x{height}+{x}+{y}")
            picture.canvas.place(x=0, y=-top)
            root.attributes("-alpha", openness)
            # drawn now, in this frame: Tk would draw when idle, and X shows what it uncovered meanwhile
            root.update_idletasks()
        if show is not None:
            picture.show(show.looks(since))
        picture.turn(now - opened)
        picture.tell(doing.shown(now))
        root.after(FRAME_MS, frame)

    root.tk.createfilehandler(sys.stdin, tkinter.READABLE, read)
    frame()
    root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1:])
