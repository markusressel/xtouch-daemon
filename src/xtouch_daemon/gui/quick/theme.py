"""
The design tokens for QML: the singleton `Theme` (`import XTouch`), with the colors of the current theme, the spacing
scale, the radii, the sizes of controls and type, and the durations of the motion. A new theme changes the colors in
place; the bindings of QML follow (and animate where a `Behavior` asks for it).
"""

import re
from typing import Any

from PyQt6.QtCore import QObject, QSettings, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]
from PyQt6.QtGui import QColor, QFont, QFontInfo, QGuiApplication

from xtouch_daemon.gui.domain.tokens import (
    CONTROL_HEIGHT,
    DISABLED_OPACITY,
    FAINT_OPACITY,
    FOCUS_DIM,
    FOCUS_WIDTH,
    HARDWARE,
    LCD_COLORS,
    PALE_CONTRAST,
    THEMES,
    DotSize,
    IconSize,
    Layer,
    Motion,
    Radius,
    Size,
    Space,
    ThemeColors,
    ThemeMode,
    Tip,
    TypeScale,
    Wash,
    contrast,
)
from xtouch_daemon.gui.quick.forms import help as help_markup

SETTINGS_KEY = "theme"


def load_mode() -> ThemeMode:
    """The theme chosen last, dark at first (or for a value that is none)."""
    value = QSettings().value(SETTINGS_KEY, ThemeMode.DARK.value)
    return ThemeMode(value) if value in ThemeMode._value2member_map_ else ThemeMode.DARK


def colors_of(colors: ThemeColors) -> dict[str, QColor]:
    return {name: QColor(value) for name, value in vars(colors).items() if name != "qt_theme"}


class Theme(QObject):
    """See the module. QML reads it as `Theme.colors.text`, `Theme.space.m`, `Theme.fade`."""

    modeChanged = pyqtSignal(arguments=[])
    motionChanged = pyqtSignal(arguments=[])

    def __init__(self, mode: ThemeMode | None = None) -> None:
        super().__init__()
        self._mode = load_mode() if mode is None else mode
        self._motion = Motion.enabled
        app = QGuiApplication.instance()
        font = app.font() if isinstance(app, QGuiApplication) else QFont()
        self._font_size = float(QFontInfo(font).pointSizeF()) or 10.0

    # -- the theme ------------------------------------------------------------------------------------------------

    @pyqtProperty(str, notify=modeChanged)
    def mode(self) -> str:  # pyright: ignore[reportRedeclaration]
        return self._mode.value

    @pyqtProperty(bool, notify=modeChanged)
    def dark(self) -> bool:  # pyright: ignore[reportRedeclaration]
        return self._mode == ThemeMode.DARK

    @pyqtSlot(str)
    def setMode(self, mode: str) -> None:
        """Another theme, kept for the next start."""
        new = ThemeMode(mode)
        QSettings().setValue(SETTINGS_KEY, new.value)
        if new != self._mode:
            self._mode = new
            self.modeChanged.emit()

    @pyqtProperty("QVariantMap", notify=modeChanged)
    def colors(self) -> dict[str, QColor]:  # pyright: ignore[reportRedeclaration]
        return colors_of(THEMES[self._mode])

    @pyqtProperty("QVariantMap", constant=True)
    def hardware(self) -> dict[str, QColor]:  # pyright: ignore[reportRedeclaration]
        """The colors of the device, the same in both themes."""
        return {name: QColor(value) for name, value in vars(HARDWARE).items()}

    @pyqtProperty("QVariantMap", constant=True)
    def lcd(self) -> dict[str, QColor]:  # pyright: ignore[reportRedeclaration]
        """The backlights of the LCDs, by their names in the file."""
        return {name: QColor(value) for name, value in LCD_COLORS.items()}

    @pyqtProperty("QVariantMap", notify=modeChanged)
    def lcdEdge(self) -> dict[str, QColor]:  # pyright: ignore[reportRedeclaration]
        """
        The outline of each backlight as a color bar or fill: `pale_edge` for one too pale on the surface of the theme
        (white and yellow on light), transparent for the others.
        """
        colors = THEMES[self._mode]
        return {
            name: QColor(colors.pale_edge if contrast(value, colors.surface) < PALE_CONTRAST else "#00000000")
            for name, value in LCD_COLORS.items()
        }

    @pyqtProperty("QVariantMap", constant=True)
    def layer(self) -> dict[str, float]:  # pyright: ignore[reportRedeclaration]
        """
        The alpha of the text color over a surface while the mouse is on it (`hover`) or presses it (`press`):
        `Theme.tint(Theme.colors.text, Theme.layer.hover)`.
        """
        return {"hover": Layer.HOVER, "press": Layer.PRESS}

    @pyqtProperty("QVariantMap", constant=True)
    def wash(self) -> dict[str, float]:  # pyright: ignore[reportRedeclaration]
        """
        The alpha of a hue over a surface, for the fill of a pill, a chip or a tone box: `rest`, `hover` and `press`
        (for one that can be clicked), and `outline` for its edge: `Theme.tint(hue, Theme.wash.rest)`; `fill`,
        `fillMuted`, `fillInactive` and `fillAbove` (above 100 %) for the fill of a volume bar over its track.
        """
        return {
            "rest": Wash.REST,
            "hover": Wash.HOVER,
            "press": Wash.PRESS,
            "outline": Wash.OUTLINE,
            "fill": Wash.FILL,
            "fillMuted": Wash.FILL_MUTED,
            "fillInactive": Wash.FILL_INACTIVE,
            "fillAbove": Wash.FILL_ABOVE,
        }

    # -- sizes ----------------------------------------------------------------------------------------------------

    @pyqtProperty("QVariantMap", constant=True)
    def space(self) -> dict[str, int]:  # pyright: ignore[reportRedeclaration]
        """The spacing scale on a 4 px grid: `xs` 4, `s` 8, `m` 12, `l` 16, `xl` 24, `xxl` 32, `xxs` 2 (hairlines)."""
        return {
            "xxs": Space.XXS,
            "xs": Space.XS,
            "s": Space.S,
            "m": Space.M,
            "l": Space.L,
            "xl": Space.XL,
            "xxl": Space.XXL,
        }

    @pyqtProperty("QVariantMap", constant=True)
    def radius(self) -> dict[str, int]:  # pyright: ignore[reportRedeclaration]
        """`small` (menu items), `medium` (buttons, fields), `large` (cards), `pill` (chips)."""
        return {"small": Radius.SMALL, "medium": Radius.MEDIUM, "large": Radius.LARGE, "pill": Radius.PILL}

    @pyqtProperty("QVariantMap", constant=True)
    def iconSize(self) -> dict[str, int]:  # pyright: ignore[reportRedeclaration]
        """
        The sizes of icons in px: `small` 14 (beside small text), `medium` 16 (in a row), `large` 18 (in a button) and
        `xlarge` 22 (in the rail and the menu bar).
        """
        return {"small": IconSize.SMALL, "medium": IconSize.MEDIUM, "large": IconSize.LARGE, "xlarge": IconSize.XLARGE}

    @pyqtProperty("QVariantMap", constant=True)
    def size(self) -> dict[str, int]:  # pyright: ignore[reportRedeclaration]
        """
        The sizes in px of the parts of controls: `checkBox`, `switchWidth`, `switchHeight`, `switchKnob`,
        `switchKnobPressed`, `switchInset`, `sliderHandle`, `sliderTrack`, `sliderLength`, `scrollBarIdle`,
        `scrollBarRest`, `scrollBarActive`, `stepWidth`, `pillHeight`, `segmentInset`, `segmentRadius`, `menuTextWidth`,
        `actionMenuWidth`, `actionMenuHeight`, `idFieldWidth`, `paneGripWidth`, `paneGripHeight`, `windowWidth`,
        `windowHeight`, `panelWindowWidth`, `panelWindowHeight`, `dragGhostWidth`, `sidePanelMinimum`,
        `configurationMinimumWidth`, `configurationMinimumHeight`, `dialogWidth`, `appIcon`, and those of the mixer:
        `mixerCompactWidth`, `mixerContentMaximum`, `mixerNarrow`, `mixerWide`, `mixerRowHeight`, `mixerRowCompact`,
        `mixerRowTwoLines`, `mixerSectionHeight`, `mixerApartHeight`, `mixerApartRule`, `mixerAccentWidth`,
        `mixerAccentHeight`, `mixerAccentHover`, `mixerNameWidth`,
        `mixerNameNarrow`, `mixerRouteWidth`, `mixerRouteNarrow`, `mixerPercentWidth`, `mixerDetailsLabel`,
        `mixerDetailsField`, `mixerLedWidth`, `mixerLedHeight`, `mixerLedGap`, `mixerLedCompact`, `mixerLedGapCompact`,
        `mixerIndent`, `mixerTreeLine`, `mixerTagWidth`, `mixerTagHeight`; and of the volume bar:
        `volumeHeight`, `volumeTrack`, `volumeTrackOutside`, `volumeUnity`,
        `volumeCapWidth`, `volumeCapHeight`, `volumeCapHover`, `volumeNotch`, `volumeTick`, `volumeTickWidth`.
        """
        return {
            "checkBox": Size.CHECK_BOX,
            "switchWidth": Size.SWITCH_WIDTH,
            "switchHeight": Size.SWITCH_HEIGHT,
            "switchKnob": Size.SWITCH_KNOB,
            "switchKnobPressed": Size.SWITCH_KNOB_PRESSED,
            "switchInset": Size.SWITCH_INSET,
            "sliderHandle": Size.SLIDER_HANDLE,
            "sliderTrack": Size.SLIDER_TRACK,
            "sliderLength": Size.SLIDER_LENGTH,
            "scrollBarIdle": Size.SCROLL_BAR_IDLE,
            "scrollBarRest": Size.SCROLL_BAR_REST,
            "scrollBarActive": Size.SCROLL_BAR_ACTIVE,
            "stepWidth": Size.STEP_WIDTH,
            "pillHeight": Size.PILL_HEIGHT,
            "segmentInset": Size.SEGMENT_INSET,
            # concentric with the frame: its radius less the gap
            "segmentRadius": Radius.MEDIUM - Size.SEGMENT_INSET,
            "menuTextWidth": Size.MENU_TEXT_WIDTH,
            "actionMenuWidth": Size.ACTION_MENU_WIDTH,
            "actionMenuHeight": Size.ACTION_MENU_HEIGHT,
            "idFieldWidth": Size.ID_FIELD_WIDTH,
            "paneGripWidth": Size.PANE_GRIP_WIDTH,
            "paneGripHeight": Size.PANE_GRIP_HEIGHT,
            "windowWidth": Size.WINDOW_WIDTH,
            "windowHeight": Size.WINDOW_HEIGHT,
            "panelWindowWidth": Size.PANEL_WINDOW_WIDTH,
            "panelWindowHeight": Size.PANEL_WINDOW_HEIGHT,
            "dragGhostWidth": Size.DRAG_GHOST_WIDTH,
            "sidePanelMinimum": Size.SIDE_PANEL_MINIMUM,
            "configurationMinimumWidth": Size.CONFIGURATION_MINIMUM_WIDTH,
            "configurationMinimumHeight": Size.CONFIGURATION_MINIMUM_HEIGHT,
            "dialogWidth": Size.DIALOG_WIDTH,
            "appIcon": Size.APP_ICON,
            "mixerCompactWidth": Size.MIXER_COMPACT_WIDTH,
            "mixerContentMaximum": Size.MIXER_CONTENT_MAXIMUM,
            "mixerNarrow": Size.MIXER_NARROW,
            "mixerWide": Size.MIXER_WIDE,
            "mixerRowHeight": Size.MIXER_ROW_HEIGHT,
            "mixerRowCompact": Size.MIXER_ROW_COMPACT,
            "mixerRowTwoLines": Size.MIXER_ROW_TWO_LINES,
            "mixerSectionHeight": Size.MIXER_SECTION_HEIGHT,
            "mixerApartHeight": Size.MIXER_APART_HEIGHT,
            "mixerApartRule": Size.MIXER_APART_RULE,
            "mixerAccentWidth": Size.MIXER_ACCENT_WIDTH,
            "mixerAccentHeight": Size.MIXER_ACCENT_HEIGHT,
            "mixerAccentHover": Size.MIXER_ACCENT_HOVER,
            "mixerNameWidth": Size.MIXER_NAME_WIDTH,
            "mixerNameNarrow": Size.MIXER_NAME_NARROW,
            "mixerRouteWidth": Size.MIXER_ROUTE_WIDTH,
            "mixerRouteNarrow": Size.MIXER_ROUTE_NARROW,
            "mixerPercentWidth": Size.MIXER_PERCENT_WIDTH,
            "mixerDetailsLabel": Size.MIXER_DETAILS_LABEL,
            "mixerDetailsField": Size.MIXER_DETAILS_FIELD,
            "mixerLedWidth": Size.MIXER_LED_WIDTH,
            "mixerLedHeight": Size.MIXER_LED_HEIGHT,
            "mixerLedGap": Size.MIXER_LED_GAP,
            "mixerLedCompact": Size.MIXER_LED_COMPACT,
            "mixerLedGapCompact": Size.MIXER_LED_GAP_COMPACT,
            "mixerIndent": Size.MIXER_INDENT,
            "mixerTreeLine": Size.MIXER_TREE_LINE,
            "paleEdge": Size.PALE_EDGE,
            "volumeHeight": Size.VOLUME_HEIGHT,
            "volumeTrack": Size.VOLUME_TRACK,
            "volumeTrackOutside": Size.VOLUME_TRACK_OUTSIDE,
            "volumeUnity": Size.VOLUME_UNITY,
            "volumeCapWidth": Size.VOLUME_CAP_WIDTH,
            "volumeCapHeight": Size.VOLUME_CAP_HEIGHT,
            "volumeCapHover": Size.VOLUME_CAP_HOVER,
            "volumeNotch": Size.VOLUME_NOTCH,
            "volumeTick": Size.VOLUME_TICK,
            "volumeTickWidth": Size.VOLUME_TICK_WIDTH,
            "mixerTagWidth": Size.MIXER_TAG_WIDTH,
            "mixerTagHeight": Size.MIXER_TAG_HEIGHT,
        }

    @pyqtProperty("QVariantMap", constant=True)
    def dot(self) -> dict[str, int]:  # pyright: ignore[reportRedeclaration]
        """The sizes of the dots that mark a state or a node, in px: `small` 8, `medium` 10."""
        return {"small": DotSize.SMALL, "medium": DotSize.MEDIUM}

    @pyqtProperty(int, constant=True)
    def focusWidth(self) -> int:  # pyright: ignore[reportRedeclaration]
        """The width in px of the outline of the focused control, and of a card that is picked or has a problem."""
        return FOCUS_WIDTH

    @pyqtProperty(float, constant=True)
    def disabledOpacity(self) -> float:  # pyright: ignore[reportRedeclaration]
        """The opacity of a control that is switched off."""
        return DISABLED_OPACITY

    @pyqtProperty(float, constant=True)
    def faintOpacity(self) -> float:  # pyright: ignore[reportRedeclaration]
        """The opacity of what can't be used now and only keeps its place."""
        return FAINT_OPACITY

    @pyqtProperty(float, constant=True)
    def focusDim(self) -> float:  # pyright: ignore[reportRedeclaration]
        """The opacity of the rows of the mixer not related to the row under the mouse."""
        return FOCUS_DIM

    @pyqtProperty(int, constant=True)
    def focusDelay(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms the mouse rests on a row before the others dim, and after it leaves before they light up again."""
        return Motion.FOCUS_DELAY

    @pyqtProperty(int, constant=True)
    def controlHeight(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Of buttons, fields and choices, so a row of them lines up."""
        return CONTROL_HEIGHT

    @pyqtProperty("QVariantMap", constant=True)
    def fontSize(self) -> dict[str, float]:  # pyright: ignore[reportRedeclaration]
        """Point sizes relative to the font of the desktop: `body`, `caption`, `section`, `title`."""
        body = self._font_size
        return {
            "body": body,
            "caption": body * TypeScale.CAPTION,
            "section": body * TypeScale.SECTION,
            "title": body * TypeScale.TITLE,
        }

    # -- motion ---------------------------------------------------------------------------------------------------

    @pyqtProperty(bool, notify=motionChanged)
    def motion(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """False: every change happens at once (tests, screenshots); the durations are 0 then."""
        return self._motion

    @motion.setter
    def motion(self, on: bool) -> None:
        if on != self._motion:
            self._motion = on
            self.motionChanged.emit()

    @pyqtProperty(int, notify=motionChanged)
    def fade(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms of a change of the look: a color, a text, a page."""
        return Motion.FADE if self._motion else 0

    @pyqtProperty(int, notify=motionChanged)
    def resize(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms of something that grows, shrinks or moves: a card, a row that comes or goes."""
        return Motion.RESIZE if self._motion else 0

    @pyqtProperty(int, notify=motionChanged)
    def follow(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms of a value that follows live state (a volume while a fader moves); 0: it jumps."""
        return Motion.FOLLOW if self._motion else 0

    @pyqtProperty(int, notify=motionChanged)
    def pulse(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms of one wave of a placeholder while it waits; 0: it stands still."""
        return Motion.PULSE if self._motion else 0

    @pyqtProperty(int, constant=True)
    def placeholderDelay(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms a page or form may take to build before its placeholder shows (a faster build shows none)."""
        return Motion.PLACEHOLDER_DELAY

    @pyqtProperty(int, constant=True)
    def meterHold(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms the loudest LED of a meter stays lit after the level falls; also with the motion off."""
        return Motion.METER_HOLD

    @pyqtProperty(int, constant=True)
    def tipDelay(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms the mouse rests on something before its tooltip shows. The style of the tooltip sets it."""
        return Tip.DELAY

    @pyqtProperty(int, constant=True)
    def tipDelayLong(self) -> int:  # pyright: ignore[reportRedeclaration]
        """Ms before the tooltip of something with a lot of mouse traffic shows, e.g. a row with buttons in it."""
        return Tip.DELAY_LONG

    @pyqtSlot(str, str, "QStringList", result=str)  # pyright: ignore[reportArgumentType]
    def tipMarkup(self, text: str, mode: str, names: list[str]) -> str:
        """
        A tooltip as rich text, colored like the help of an option (`help_text`): the words of the configuration in
        their colors, the controls in bold, `code`, `names` in the color of the channels; its line breaks kept.
        `mode` is the theme's, so that a binding follows it.
        """
        return help_markup.tip_text(text, help_markup.colors_of(mode), names)

    @pyqtSlot(str, result=str)  # pyright: ignore[reportArgumentType]
    def resolveMarkup(self, markup: str) -> str:
        """
        Rich text with the theme colors named as `@channel` in it as colors (`#61afef`), and its links in the accent.
        A name that is no color stays as it is.
        """
        colors = self.colors
        link = f'<a style="color: {colors["accent"].name()}" href='

        def color_of(match: re.Match[str]) -> str:
            color = colors.get(match.group(1))
            if color is None:
                return match.group(0)
            return color.name(QColor.NameFormat.HexArgb if color.alpha() < 255 else QColor.NameFormat.HexRgb)

        return re.sub(r"@([a-z_]+)", color_of, markup.replace("<a href=", link))

    def values(self) -> dict[str, Any]:
        """Everything as plain values, for tests."""
        return {"mode": self.mode, "colors": self.colors, "space": self.space, "fade": self.fade}
