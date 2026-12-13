"""
The design tokens (spacing, radii, type scale) and the colors of both themes and of the hardware.

Every text color is chosen for a contrast of at least 4.5:1 (WCAG 2.2 AA) on the surfaces it is used on, and the
outlines of controls for at least 3:1, in both themes; the comments say which pairs were measured.
"""

from dataclasses import dataclass
from enum import StrEnum


class Entity(StrEnum):
    """
    The things of the configuration that have a color of their own (`ThemeColors`): states (modes are states too),
    channels (and what else a slot can show: pools, people), slots, and presence: a condition that asks whether a
    channel or a member of a pool is there (`browser plays`), in a hue apart from the channel it asks about.
    """

    STATE = "state"
    CHANNEL = "channel"
    PRESENCE = "presence"
    SLOT = "slot"


class ThemeMode(StrEnum):
    DARK = "dark"
    LIGHT = "light"


# -- spacing, sizes and type: the same in both themes -------------------------------------------------------------


class Space:
    """The spacing scale, on a 4 px grid: margins and gaps use these, so the window lines up."""

    XXS = 2
    """Half a step: the hairline gap between neighbors and the padding of the smallest controls."""
    XS = 4
    S = 8
    M = 12
    L = 16
    XL = 24
    XXL = 32


class Radius:
    SMALL = 4
    """Menu items, tool buttons, scroll bars."""
    MEDIUM = 6
    """Buttons and fields."""
    LARGE = 8
    """Cards."""
    PILL = 12
    """Chips: half their height, so they are round at the ends."""


class Motion:
    """How long things take to change: short enough not to wait for, long enough to follow (as on Android)."""

    RESIZE = 200
    """A card that grows or shrinks, or a row that comes or goes, in ms."""
    FADE = 150
    """A change of the look that fades (a color, a text, a page), in ms."""
    METER_HOLD = 1000
    """How long the loudest LED of a meter stays lit after the level falls, in ms: it is not motion, it stays with
    the motion off."""
    FOLLOW = 70
    """A value that follows live state, e.g. a volume while a fader of the control surface moves, in ms: shorter than
    the 100 ms between two updates at 10 Hz, so it arrives before the next one and never lags behind."""
    FOCUS_DELAY = 150
    """How long the mouse rests on a row of the mixer before the rows not related to it dim, and before they light up
    again after it leaves, in ms: a mouse that crosses the rows doesn't make them flicker. Not motion: it stays with
    the motion off."""
    PULSE = 1400
    """One wave of a placeholder while it waits (a row brightens and dims, the next a little later), in ms: what
    moves says that something is coming."""
    PLACEHOLDER_DELAY = 100
    """How long a page or form may take to build before a placeholder shows for it, in ms: a faster build shows the
    content directly. A display rule, not a wait for work: it applies with the motion off too."""
    enabled = True
    """False: every change happens at once (in tests and screenshots, see `gui/quick/theme.py`)."""


CONTROL_HEIGHT = 32
"""The height of buttons, fields and choices (incl. the border), so a row of them lines up."""

FOCUS_WIDTH = 2
"""The width of the outline of the control that has the keyboard focus, in px."""

DISABLED_OPACITY = 0.6
"""The opacity of a control that is switched off."""
FAINT_OPACITY = 0.3
"""The opacity of what can't be used now and only keeps its place, e.g. the color bar of an output not connected."""
FOCUS_DIM = 0.38
"""The opacity of the rows of the mixer not related to the row under the mouse."""


class Size:
    """The sizes of the parts of controls, in px, that no other token covers: the style and the controls use these."""

    CHECK_BOX = 18
    SWITCH_WIDTH = 40
    SWITCH_HEIGHT = 22
    SWITCH_KNOB = 16
    SWITCH_KNOB_PRESSED = 20
    """The knob of a switch gets wider while it is pressed."""
    SWITCH_INSET = 3
    """The gap between the knob and the track."""
    SLIDER_HANDLE = 16
    SLIDER_TRACK = 4
    SLIDER_LENGTH = 160
    SCROLL_BAR_IDLE = 2
    """The handle of a scroll bar that can't be dragged."""
    SCROLL_BAR_REST = 6
    SCROLL_BAR_ACTIVE = 8
    """The handle of a scroll bar under the mouse or dragged."""
    STEP_WIDTH = 24
    """The buttons of a spin box."""
    PILL_HEIGHT = 24
    SEGMENT_INSET = 2
    """
    The gap between the frame of a segmented control and its buttons: the border and a pixel. The buttons are as
    round as the frame there (`Radius.MEDIUM - SEGMENT_INSET`), so the thumb follows its outline.
    """
    APP_ICON = 64
    """The icon of the project in *Help > About*."""
    MENU_TEXT_WIDTH = 320
    """The widest line of the description of a menu item."""
    ACTION_MENU_WIDTH = 380
    ACTION_MENU_HEIGHT = 460
    """The highest an action menu gets before it scrolls."""
    ID_FIELD_WIDTH = 200
    """The field of the id in the title of an inspector."""
    PANE_GRIP_WIDTH = 4
    PANE_GRIP_HEIGHT = 36
    """The grip on the handle between two panes."""
    WINDOW_WIDTH = 1280
    WINDOW_HEIGHT = 1000
    """The size the main window opens with, as far as the screen allows."""
    PANEL_WINDOW_WIDTH = 720
    PANEL_WINDOW_HEIGHT = 320
    """The size a panel opens with when it is moved out of the window (the height it kept, if that is more)."""
    DRAG_GHOST_WIDTH = 280
    """The picture of a panel that follows the mouse while its header is dragged."""
    SIDE_PANEL_MINIMUM = 240
    """The least width of a panel at the left or right of the configuration."""
    CONFIGURATION_MINIMUM_WIDTH = 400
    CONFIGURATION_MINIMUM_HEIGHT = 200
    """The least size of the configuration between the panels at its sides, above and under it."""
    DIALOG_WIDTH = 460
    """The widest a dialog gets: a card, not a page."""
    MIXER_WINDOW_WIDTH = 960
    MIXER_WINDOW_HEIGHT = 720
    """The size the mixer opens with the first time, as far as the screen allows."""
    MIXER_COMPACT_WIDTH = 520
    MIXER_COMPACT_HEIGHT = 640
    """The size of the compact mixer the first time: a side of a laptop's screen."""
    MIXER_CONTENT_MAXIMUM = 1120
    """The widest the rows get: a wide window keeps them in the middle, the parts of a row close together."""
    MIXER_NARROW = 640
    """Below this width a row takes two lines, and its dropdown goes into its details."""
    MIXER_WIDE = 1000
    """From this width the name and the dropdown of a row are wider."""
    MIXER_ROW_HEIGHT = 48
    MIXER_ROW_COMPACT = 34
    MIXER_ROW_TWO_LINES = 76
    """A row of the mixer: one line, compact (without the subtitle), and two lines in a narrow window."""
    MIXER_SECTION_HEIGHT = 40
    """The heading of a section, with the room above it."""
    MIXER_APART_HEIGHT = 72
    MIXER_APART_RULE = 2
    """
    The heading of a section set apart from the volumes (Sound cards), with the room above it, and the thickness of the
    line across the list over it.
    """
    MIXER_ACCENT_WIDTH = 4
    MIXER_ACCENT_HEIGHT = 26
    MIXER_ACCENT_HOVER = 6
    """The color bar of a row under the mouse: wider, it shows the rows that belong together."""
    """The bar at the left of a row in the color of the channel that takes it (the LCD of its strip)."""
    MIXER_NAME_WIDTH = 240
    MIXER_NAME_NARROW = 150
    MIXER_ROUTE_WIDTH = 220
    MIXER_ROUTE_NARROW = 160
    """The name of a row and the dropdown of where it plays to, in a wide window and in a narrower one."""
    MIXER_PERCENT_WIDTH = 64
    """The volume beside the meter of a row: room for `150 %` and, under it, `+10.6 dB`."""
    MIXER_DETAILS_LABEL = 120
    MIXER_DETAILS_FIELD = 320
    """The labels of the details of a row, and the widest a dropdown or slider of them gets."""
    MIXER_LED_WIDTH = 6
    MIXER_LED_HEIGHT = 3
    MIXER_LED_GAP = 2
    """An LED of the meter of a row (its 8 LEDs stacked from the bottom), and the gap between two."""
    MIXER_INDENT = 28
    """How far a row under a channel stands in from the channel's row."""
    MIXER_TREE_LINE = 1
    """The lines from a channel down to the rows under it."""
    PALE_EDGE = 1
    """The outline of a color bar or fill too pale for the surface (`pale_edge`)."""
    MIXER_LED_COMPACT = 2
    MIXER_LED_GAP_COMPACT = 1
    """The same in a compact row."""
    VOLUME_HEIGHT = 28
    """The height of a volume bar: where the mouse grabs it, taller than what it draws."""
    VOLUME_TRACK = 4
    """The height of the track of a volume bar."""
    VOLUME_TRACK_OUTSIDE = 1
    """The height of the track where a bar shows more than it takes (a bar in a group whose others go further)."""
    VOLUME_UNITY = 14
    """The height of the line across the track at 100 %: the notches of a group stand in one column."""
    VOLUME_CAP_WIDTH = 4
    VOLUME_CAP_HEIGHT = 16
    VOLUME_CAP_HOVER = 20
    """The cap of a volume bar (a fader cap seen from the side), and its height while the mouse is on the bar."""
    VOLUME_NOTCH = 5
    VOLUME_TICK = 3
    VOLUME_TICK_WIDTH = 1
    """The ticks under the track of a volume bar: the one of the notch (100 %, or the middle of a balance), the others,
    and their width."""
    MIXER_TAG_WIDTH = 22
    MIXER_TAG_HEIGHT = 18
    """The tag with the number of the strip of the control surface that shows a row."""


class IconSize:
    """The sizes of icons, in px: the same icon is the same size everywhere."""

    SMALL = 14
    """Beside small text: a pill, a chip, the problems of the footer."""
    MEDIUM = 16
    """In a row of a list or a segmented button."""
    LARGE = 18
    """In a button, a menu item and a tab."""
    XLARGE = 22
    """In the rail and the menu bar of the window."""


class DotSize:
    """The sizes of the dots that mark a state or a node on a rail, in px."""

    SMALL = 8
    MEDIUM = 10


class Tip:
    """How long the mouse rests on something before its tooltip shows, in ms."""

    DELAY = 400
    DELAY_LONG = 600
    """For a tooltip that sits on something that has a lot of mouse traffic (a row with buttons in it)."""


class TypeScale:
    """Font sizes relative to the font of the desktop, so the user's choice of size is kept."""

    CAPTION = 0.9
    TITLE = 1.6
    SECTION = 1.3


# -- colors ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ThemeColors:
    """The color tokens of a theme. `surface` is the window, `raised` a card on it, `sunken` a field."""

    qt_theme: str
    surface: str
    raised: str
    sunken: str
    chrome: str
    """The header and the footer."""
    border: str
    """Decorative lines: cards, dividers (no contrast needed)."""
    control_border: str
    """The outline of fields, buttons and switches: 3:1 on surface, raised and sunken."""
    text: str
    text_muted: str
    """Hints and help: 4.5:1 on every surface."""
    placeholder: str
    """Placeholders show the defaults here, so they are text too: 4.5:1 on sunken."""
    accent: str
    accent_hover: str
    on_accent: str
    """Text and icons on an accent background: 4.5:1 on accent and accent_hover."""
    focus: str
    """The outline of the control with the keyboard focus (the accent), 3:1 on every surface it sits on."""
    accent_tint: str
    """The background of a selected item (navigation, menu): text keeps 4.5:1 on it."""
    error: str
    warning: str
    success: str
    tone_good: str
    tone_warn: str
    tone_bad: str
    tone_neutral: str
    """The texts of the pills, 4.5:1 on their tinted backgrounds."""
    scrim: str
    """What the window shows over its content while a dialog is open: black at 30 % (`#4d000000`)."""
    state: str
    channel: str
    slot: str
    pale_edge: str
    """
    The outline of a color too pale on `surface` (contrast below PALE_CONTRAST, e.g. a white LCD on the light theme),
    so its bar shows; transparent where none needs one.
    """
    presence: str
    """
    The colors of the things the configuration is made of (see `Entity`), everywhere in the window: in the help, as
    chips, on the rail. Hues of their own, apart from the tones (good, warning, bad) and the accent (what can be
    clicked): 4.5:1 on every surface as text; chips have text in `text` on a tint of them.
    """


THEMES = {
    # One Dark. text on raised 10.2:1; text_muted 6.5 (raised) / 5.9 (sunken); control_border 3.3 (raised) / 4.0
    # (sunken) / 3.6 (surface); on_accent 8.0 on accent, 9.4 on accent_hover; error 5.2..6.3; placeholder 5.2 on
    # sunken; the pill texts 4.9..6.4 on their tints; state, channel, slot 5.1..5.4 on raised, text 6.5 on their chips;
    # presence 6.5 on raised
    ThemeMode.DARK: ThemeColors(
        qt_theme="one_dark_two",
        surface="#282c34",
        raised="#2e333d",
        sunken="#21252b",
        chrome="#21252b",
        border="#3b414d",
        control_border="#7a8294",
        text="#e6e6e6",
        text_muted="#a9b1bd",
        placeholder="#8f96a3",
        accent="#61afef",
        accent_hover="#7cbdf2",
        focus="#61afef",
        on_accent="#0d1117",
        accent_tint="#303e4e",
        error="#ef8891",
        warning="#e5c07b",
        success="#98c379",
        tone_good="#98c379",
        tone_warn="#e5c07b",
        tone_bad="#ef8891",
        tone_neutral="#b1b8c4",
        scrim="#4d000000",
        state="#d48fe7",
        channel="#56b6c2",
        slot="#d19a66",
        pale_edge="#00000000",
        presence="#b5c25a",
    ),
    # GitHub light. text_muted 5.7 (surface) / 6.1 (white); control_border 3.2 / 3.5; on_accent 5.2 on accent, 5.9
    # on accent_hover; error 5.0, success 4.8, warning 4.6 on surface; the pill texts 4.9..6.5 on their tints; state,
    # channel, slot 4.7 on surface, 5.0 on white, text 11 on their chips; presence 5.3 on surface, 5.6 on white
    ThemeMode.LIGHT: ThemeColors(
        qt_theme="github_light",
        surface="#f6f8fa",
        raised="#ffffff",
        sunken="#ffffff",
        chrome="#ffffff",
        border="#d0d7de",
        control_border="#818b98",
        text="#1f2328",
        text_muted="#59636e",
        placeholder="#59636e",
        accent="#0969da",
        accent_hover="#0860ca",
        focus="#0969da",
        on_accent="#ffffff",
        accent_tint="#dce8f6",
        error="#cf222e",
        warning="#9a6700",
        success="#1a7f37",
        tone_good="#116329",
        tone_warn="#7d4e00",
        tone_bad="#a40e26",
        tone_neutral="#59636e",
        scrim="#4d000000",
        state="#8250df",
        channel="#0f7b84",
        slot="#bc4c00",
        pale_edge="#8c959f",
        presence="#5c6f00",
    ),
}

PALE_CONTRAST = 1.5
"""Below this contrast on the surface a color of an LCD gets an outline (`pale_edge`): white and yellow on light."""


def luminance(color: str) -> float:
    """The relative luminance of a color `#rrggbb` (WCAG 2.2)."""
    channels = [int(color.lstrip("#")[-6:][at : at + 2], 16) / 255 for at in (0, 2, 4)]
    red, green, blue = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(first: str, second: str) -> float:
    """The contrast ratio of two colors, 1 to 21 (WCAG 2.2)."""
    lighter, darker = sorted((luminance(first), luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


TINT_ALPHA = 30
"""How strongly a color tints a background (pills, chips, the problems button), of 255."""


class Layer:
    """
    The alpha of the text color over a surface when the mouse is on it (hover) or presses it. The surface keeps its
    own color, so it works on every background.
    """

    HOVER = 0.08
    PRESS = 0.16


class Wash:
    """The alpha of a hue (a tone, a state, a channel) over a surface: the fill of a pill, a chip or a tone box."""

    REST = TINT_ALPHA / 255
    HOVER = 0.24
    PRESS = 0.32
    OUTLINE = 0.5
    """An outline or a handle in the hue, softer than the hue itself."""
    FILL = 0.65
    """The fill of a volume bar over its track: the hue toned down toward the grey of the track, so a list of bars
    stays calm; the color bar of the row keeps the full hue, and the cap is bright."""
    FILL_MUTED = 0.3
    """The fill of a muted volume bar: far softer than `FILL`, still in its hue."""
    FILL_ABOVE = 0.9
    """The fill of a volume bar above 100 % (the sound is amplified): brighter than `FILL`."""
    FILL_INACTIVE = 0.22
    """The fill of the volume bar of a row not in use (nothing plays, a choice not chosen): nearly the track's grey,
    a trace of its hue; the cap stays bright, the bar works."""


LCD_COLORS = {
    "off": "#1a1c1f",
    "red": "#ff4d4d",
    "green": "#3ee06a",
    "yellow": "#ffd23f",
    "blue": "#5a86ff",
    "magenta": "#e64dff",
    "cyan": "#3fe0e6",
    "white": "#eef1f4",
}
"""The backlights of the LCDs, as bright as they look on the device; LCD_TEXT keeps 5.6:1 or more on each."""

LCD_TEXT = "#101215"
"""Dark marks on a backlight, e.g. the tick on a light color of the color picker."""


@dataclass(frozen=True)
class Hardware:
    """
    The colors of the device, the same in both themes: the preview shows the hardware, which is black. The labels
    printed on it keep 4.5:1 or more on the strip; the LEDs have their real colors.
    """

    panel_top: str = "#1b1e23"
    panel_bottom: str = "#0e1013"
    panel_edge: str = "#30343c"
    strip_top: str = "#22252b"
    strip_bottom: str = "#1a1d22"
    strip_edge: str = "#2f333b"
    print: str = "#c3c8d0"
    """Printed labels (the type of a strip, the buttons): 9.1:1 on the strip."""
    print_dim: str = "#9298a2"
    """Fine print (the scale of the fader): 5.3:1 on the strip."""
    rec: str = "#ff3b3b"
    solo: str = "#ffc928"
    mute: str = "#ff3b3b"
    select: str = "#34d65c"
    ring: str = "#ff9a2e"
    meter_low: str = "#34d65c"
    meter_mid: str = "#ff9f1c"
    meter_high: str = "#ff3b3b"
    led_off: str = "#30343c"
    key: str = "#5c6168"
    """An unlit button: gray rubber, its LED color shows only as a tint."""
    lcd_bezel: str = "#060708"
    knob_top: str = "#4b515b"
    knob_bottom: str = "#1d2025"
    collar_inner: str = "#2b2e33"
    collar_outer: str = "#4a4e55"
    """The gray collar around the knob that holds the LEDs of the ring."""
    slot: str = "#050607"
    cap_top: str = "#d5d9df"
    cap_bottom: str = "#80868f"
    cap_line: str = "#1b1d21"
    tag: str = "#c3c8d0"
    tag_text: str = "#1a1d22"
    """The number of the strip on the light tag at the bottom: 9.5:1."""
    badge: str = "#c9283a"
    badge_text: str = "#ffffff"
    """On the problems badge: 5.5:1."""
    lcd_text: str = LCD_TEXT
    """The characters of an LCD over its backlight."""


HARDWARE = Hardware()
