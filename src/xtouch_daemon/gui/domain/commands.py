"""
A command as one line of text, the way the GUI shows and takes it: the program and its arguments, quoted as in a
shell (`notify-send 'Volume {value}'`), split like the configuration splits it (`config.values.Command`). `tokens()`
says what each part of the line is, for its colors; `problem_of()` what is wrong with it.
"""

import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from xtouch_daemon.config.bindings import PLACEHOLDERS

type TokenKind = Literal["program", "placeholder", "quote"]

_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
_SPECIAL = re.compile(r"[\s'\"\\]")
"""What makes an argument need quotes in the line: a space, a quote, a backslash."""


@dataclass(frozen=True)
class Token:
    start: int
    length: int
    kind: TokenKind


@dataclass(frozen=True)
class Problem:
    start: int
    length: int
    message: str


def command_text(value: object) -> str:
    """
    The line of a command: a string as it is written, a list joined with spaces, an argument with a space or a quote
    in quotes.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list | tuple):
        return " ".join(_quoted(str(part)) for part in value)  # pyright: ignore[reportUnknownVariableType]
    return str(value)


def _quoted(part: str) -> str:
    return shlex.quote(part) if part == "" or _SPECIAL.search(part) else part


@dataclass
class _Word:
    start: int
    end: int
    quotes: list[int]
    """Where the quotes that open and close parts of it are."""


def _words(text: str) -> tuple[list[_Word], int | None]:
    """
    The words of the line as `shlex.split` sees them (POSIX: quotes and backslashes, no comments), with where they are,
    and where a quote opens that is never closed (None: all are closed).
    """
    words: list[_Word] = []
    word: _Word | None = None
    quote: str | None = None
    opened = 0
    at = 0
    while at < len(text):
        char = text[at]
        if quote is not None:
            if char == quote:
                assert word is not None
                word.quotes.append(at)
                quote = None
            elif char == "\\" and quote == '"' and at + 1 < len(text):
                at += 1
        elif char.isspace():
            if word is not None:
                word.end = at
                words.append(word)
                word = None
        else:
            if word is None:
                word = _Word(at, len(text), [])
            if char in "'\"":
                quote, opened = char, at
                word.quotes.append(at)
            elif char == "\\":
                at += 1
        at += 1
    if word is not None:
        word.end = len(text)
        words.append(word)
    return words, opened if quote is not None else None


def tokens(text: str) -> list[Token]:
    """The parts of the line to color: the program (its first word), the placeholders, the quotes."""
    words, _ = _words(text)
    found: list[Token] = []
    if words:
        found.append(Token(words[0].start, words[0].end - words[0].start, "program"))
    for word in words:
        found.extend(Token(at, 1, "quote") for at in word.quotes)
    found.extend(Token(match.start(), len(match[0]), "placeholder") for match in _PLACEHOLDER.finditer(text))
    return found


def problem_of(text: str, placeholders: Sequence[str]) -> Problem | None:
    """
    What is wrong with the line, where: a quote that is never closed, or a placeholder this command can't take
    (`placeholders`: the ones it can, e.g. `{value}` is not for a `watch`). None for nothing.
    """
    _, opened = _words(text)
    if opened is not None:
        return Problem(opened, len(text) - opened, f"the quote {text[opened]} is not closed")
    for match in _PLACEHOLDER.finditer(text):
        name = match[1]
        if name in PLACEHOLDERS and name not in placeholders:
            allowed = ", ".join(f"{{{other}}}" for other in placeholders) or "none"
            return Problem(match.start(), len(match[0]), f"{match[0]} is not for this program (it takes: {allowed})")
    return None


def offers(placeholders: Sequence[str], text: str, cursor: int) -> list[str]:
    """The placeholders to offer for what is typed before the cursor: all after a `{`, those that start like it."""
    before = text[:cursor]
    opened = before.rfind("{")
    if opened < 0 or "}" in before[opened:] or " " in before[opened:]:
        return []
    typed = before[opened + 1 :]
    return [f"{{{name}}}" for name in placeholders if name.startswith(typed)]


def partial_length(text: str, cursor: int) -> int:
    """How many characters before the cursor are the placeholder being typed (from its `{`), 0 for none."""
    before = text[:cursor]
    opened = before.rfind("{")
    return cursor - opened if opened >= 0 and "}" not in before[opened:] and " " not in before[opened:] else 0
