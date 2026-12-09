"""
The brain of `CommandField.qml`, a command typed as one line (`gui/domain/commands.py`): `CommandHelper` colors the
program and the placeholders in the document of its `TextEdit`, underlines what is wrong, says what, and offers the
placeholders the command can take.
"""

from typing import Any

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]
from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument
from PyQt6.QtQml import qmlRegisterType
from PyQt6.QtQuick import QQuickTextDocument

from xtouch_daemon.gui.domain.commands import Problem, offers, partial_length, problem_of, tokens

URI = "XTouch.Commands"
"""The module QML imports `CommandHelper` from (`import XTouch.Commands`)."""


class _Highlighter(QSyntaxHighlighter):
    def __init__(self, helper: CommandHelper, document: QTextDocument) -> None:
        super().__init__(document)
        self.helper = helper

    def highlightBlock(self, text: str | None) -> None:
        text = text or ""
        for token in tokens(text):
            look = QTextCharFormat()
            if token.kind == "program":
                look.setFontWeight(QFont.Weight.Bold)
            elif token.kind == "placeholder":
                look.setForeground(self.helper.palette("accent"))
            else:
                look.setForeground(self.helper.palette("text_muted"))
            # a quote or a placeholder in the program keeps its weight
            if token.kind != "program":
                self.mergeFormat(token.start, token.length, look)
            else:
                self.setFormat(token.start, token.length, look)
        problem = self.helper.problem_at(text)
        if problem is not None:
            wrong = QTextCharFormat()
            wrong.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            wrong.setUnderlineColor(self.helper.palette("error"))
            self.mergeFormat(problem.start, problem.length, wrong)

    def mergeFormat(self, start: int, length: int, look: QTextCharFormat) -> None:
        """Adds `look` to the formats the characters already have (`setFormat` replaces them)."""
        for at in range(start, start + length):
            merged = self.format(at)
            merged.merge(look)
            self.setFormat(at, 1, merged)


class CommandHelper(QObject):
    """
    Set its `document` (the `textDocument` of the `TextEdit`), the `placeholders` the command can take and its
    `colors` (`Theme.colors`).
    """

    changed = pyqtSignal(arguments=[])
    problemChanged = pyqtSignal(arguments=[])

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)  # pyright: ignore[reportArgumentType]
        self._placeholders: tuple[str, ...] = ()
        self._colors: dict[str, Any] = {}
        self._problem = ""
        self._highlighter: _Highlighter | None = None
        self._document: QTextDocument | None = None

    @pyqtProperty(QQuickTextDocument)  # pyright: ignore[reportArgumentType]
    def document(self) -> QQuickTextDocument | None:  # pyright: ignore[reportRedeclaration]
        return None

    @document.setter
    def document(self, document: QQuickTextDocument) -> None:
        inner = document.textDocument()
        assert inner is not None
        self._document = inner
        self._highlighter = _Highlighter(self, inner)
        inner.contentsChanged.connect(self._read)

    @pyqtProperty("QStringList", notify=changed)
    def placeholders(self) -> list[str]:  # pyright: ignore[reportRedeclaration]
        return list(self._placeholders)

    @placeholders.setter
    def placeholders(self, placeholders: list[str]) -> None:
        self._placeholders = tuple(placeholders)
        self._changed()

    @pyqtProperty("QVariantMap", notify=changed)
    def colors(self) -> dict[str, Any]:  # pyright: ignore[reportRedeclaration]
        return self._colors

    @colors.setter
    def colors(self, colors: dict[str, Any]) -> None:
        self._colors = dict(colors)
        self._changed()

    @pyqtProperty(str, notify=problemChanged)
    def problem(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What is wrong with the line, "" for nothing."""
        return self._problem

    def palette(self, name: str) -> QColor:
        return QColor(self._colors.get(name, "#808080"))

    def problem_at(self, text: str) -> Problem | None:
        return problem_of(text, self._placeholders)

    def _changed(self) -> None:
        self.changed.emit()
        if self._highlighter is not None:
            self._highlighter.rehighlight()
        self._read()

    def _read(self) -> None:
        text = self._document.toPlainText() if self._document is not None else ""
        found = problem_of(text, self._placeholders)
        message = found.message if found is not None else ""
        if message != self._problem:
            self._problem = message
            self.problemChanged.emit()

    @pyqtSlot(str, int, result="QStringList")
    def offer(self, text: str, cursor: int) -> list[str]:
        """The placeholders to offer for what is typed before `cursor` (after a `{`)."""
        return offers(self._placeholders, text, cursor)

    @pyqtSlot(str, int, result="int")
    def partialLength(self, text: str, cursor: int) -> int:
        """How many characters before `cursor` the offered placeholder replaces."""
        return partial_length(text, cursor)


_registered = False


def register() -> None:
    """Makes `CommandHelper` known to QML as `XTouch.Commands` 1.0; once for the process."""
    global _registered
    if _registered:
        return
    _registered = True
    qmlRegisterType(CommandHelper, URI, 1, 0, "CommandHelper")
