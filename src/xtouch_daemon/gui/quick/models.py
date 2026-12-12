"""
Lists for QML that change row by row: `KeyedListModel` holds rows as (key, values); `show(rows)` compares the keys
with the rows it has and tells QML which rows went, came or changed, so a delegate that stays is changed in place
(its values animate) and QML animates the ones that come and go. A delegate reads its values as `row.<name>` and its
key as `key`.
"""

import difflib
from collections.abc import Mapping, Sequence
from typing import Any

from PyQt6.QtCore import (
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    pyqtProperty,
    pyqtSignal,
)  # pyright: ignore[reportUnknownVariableType]

Row = tuple[str, Mapping[str, Any]]
NO_PARENT = QModelIndex()
KEY = Qt.ItemDataRole.UserRole + 1
VALUES = Qt.ItemDataRole.UserRole + 2


class KeyedListModel(QAbstractListModel):
    """See the module."""

    countChanged = pyqtSignal(arguments=[])

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.rows: list[Row] = []

    @pyqtProperty(int, notify=countChanged)
    def count(self) -> int:  # pyright: ignore[reportRedeclaration]
        return len(self.rows)

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = NO_PARENT) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def roleNames(self) -> dict[int, QByteArray]:
        return {KEY: QByteArray(b"key"), VALUES: QByteArray(b"row")}

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self.rows):
            return None
        key, values = self.rows[index.row()]
        if role == KEY:
            return key
        if role == VALUES:
            return dict(values)
        return None

    def keys(self) -> list[str]:
        return [key for key, _ in self.rows]

    def show(self, rows: Sequence[Row]) -> None:
        """
        The new rows: by their keys, rows go, come, move or change in place. Keys are unique. A row that stays but
        changes its place moves (QML glides it with the `move` transition of its list); the fewest rows move: those
        out of the longest run that keeps its order.
        """
        before = len(self.rows)
        wanted = {key for key, _ in rows}
        at = len(self.rows)
        while at > 0:
            end = at
            while at > 0 and self.rows[at - 1][0] not in wanted:
                at -= 1
            if at < end:
                self.beginRemoveRows(NO_PARENT, at, end - 1)
                del self.rows[at:end]
                self.endRemoveRows()
            else:
                at -= 1
        here = set(self.keys())
        order = [key for key, _ in rows if key in here]
        matcher = difflib.SequenceMatcher(a=self.keys(), b=order, autojunk=False)
        stay = {order[block.b + i] for block in matcher.get_matching_blocks() for i in range(block.size)}
        for place, key in enumerate(order):
            if key in stay:
                continue
            keys = self.keys()
            source = keys.index(key)
            target = keys.index(order[place - 1]) + 1 if place else 0
            if target in (source, source + 1):
                continue
            self.beginMoveRows(NO_PARENT, source, source, NO_PARENT, target)
            row = self.rows.pop(source)
            self.rows.insert(target - 1 if target > source else target, row)
            self.endMoveRows()
        index = 0
        while index < len(rows):
            if index < len(self.rows) and self.rows[index][0] == rows[index][0]:
                if self.rows[index] != rows[index]:
                    self.rows[index] = rows[index]
                    self.dataChanged.emit(self.index(index), self.index(index), [VALUES])
                index += 1
                continue
            end = index
            while end < len(rows) and rows[end][0] not in here:
                end += 1
            self.beginInsertRows(NO_PARENT, index, end - 1)
            self.rows[index:index] = list(rows[index:end])
            self.endInsertRows()
            index = end
        if len(self.rows) != before:
            self.countChanged.emit()
