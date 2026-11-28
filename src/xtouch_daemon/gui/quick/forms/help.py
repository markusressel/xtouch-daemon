"""
The help of an option as styled text for QML (Qt's `Text.StyledText`, which builds no document and is much cheaper than
rich text; it has `<b>`, `<font color>`, `<a>` and `<br>`, but no `<code>`, `<span>` or `style`): the docstring with
`code` in the color of the text (a monospace font is not possible), the words for the things of the configuration
(states, channels, slots) in their colors, the controls of the device in bold, and under it what an unset option takes
and the link to the documentation. The same words the documentation colors (docs/javascripts/entities.js).
"""

import html
import re

from xtouch_daemon.gui.domain.tokens import THEMES, ThemeColors, ThemeMode

_ENTITY_WORDS = re.compile(r"\b(states?|modes?|channels?|pools?|slots?|people|persons?|applications?)\b", re.IGNORECASE)
_CONTROL_WORDS = re.compile(r"\b(?:Select|Mute|Solo|Rec)\b|\b(?:faders?|encoders?|LCDs?|LED rings?)\b")
_ENTITY_CODE = re.compile(r"\[?(state|mode|channel|pool|people|person|apps|devices|present|slots?|controls)\b")
_ENTITY_OF = {
    "state": "state",
    "mode": "state",
    "channel": "channel",
    "pool": "channel",
    "people": "channel",
    "person": "channel",
    "apps": "channel",
    "devices": "channel",
    "present": "presence",
    "application": "channel",
    "slot": "slot",
    "controls": "slot",
}
LEARN_MORE = "Learn more"
WHOLE_DEFAULT = 24
"""The longest default kept on one line: a longer one wraps like the text."""


def colors_of(mode: str) -> ThemeColors:
    return THEMES[ThemeMode(mode)] if mode in ThemeMode._value2member_map_ else THEMES[ThemeMode.DARK]


def _hue(word: str, colors: ThemeColors) -> str:
    word = word.lower()
    return getattr(colors, _ENTITY_OF[word if word in _ENTITY_OF else word.removesuffix("s")])


def _font(color: str, text: str) -> str:
    return f'<font color="{color}">{text}</font>'


def help_text(text: str, colors: ThemeColors) -> str:
    """A docstring as styled text (see the module)."""

    def colored(match: re.Match[str]) -> str:
        return _font(_hue(match[1], colors), match[0])

    parts: list[str] = []
    for index, part in enumerate(html.escape(part) for part in text.split("`")):
        if not index % 2:
            part = _CONTROL_WORDS.sub(lambda match: _font(colors.text, f"<b>{match[0]}</b>"), part)
            parts.append(_ENTITY_WORDS.sub(colored, part))
        elif match := _ENTITY_CODE.match(part):
            parts.append(_font(_hue(match[1], colors), part))
        else:
            parts.append(_font(colors.text, part))
    return "".join(parts)


def help_tail(colors: ThemeColors, default: str | None = None, link: str | None = None) -> str:
    """The end of a help, on a line of its own: a muted DEFAULT and the value in the color of the text, and the link."""
    parts: list[str] = []
    if default:
        value = html.escape(default)
        if len(default) <= WHOLE_DEFAULT:
            value = value.replace(" ", "&nbsp;")
        label = f'<font color="{colors.text_muted}" size="2"><b>DEFAULT</b></font>'
        parts.append(f"{label}&nbsp;{_font(colors.text, f'&nbsp;{value}&nbsp;')}")
    if link:
        parts.append(f'<a href="{html.escape(link)}">{LEARN_MORE.replace(" ", "&nbsp;")}&nbsp;↗</a>')
    return ("&nbsp;" * 5).join(parts)


def help_html(text: str, mode: str, link: str | None = None, default: str | None = None) -> str:
    """The help of an option in the theme `mode`: the text, then on a line of its own the default and the link."""
    colors = colors_of(mode)
    tail = help_tail(colors, default, link)
    if not text:
        return tail
    return help_text(text, colors) + (f"<br>{tail}" if tail else "")
