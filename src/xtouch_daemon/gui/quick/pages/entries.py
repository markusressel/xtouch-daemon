"""
What the pages Channels and States share: a list of entries with a pane of its own, picking and stepping, Add,
Duplicate, Remove, the rename of an id and the Edit menu. QML shows it with `EntryPage`.

A page sets `PANE`, `HINT`, `HINT_PAGE` and `PASTE`, and fills in the hooks (`current_key`, `has_entry`, `_pick`, ...).
It puts the rows into `_entries` and what the right of the page shows into `_inspector`, and emits `inspectorChanged`
for the second and `selectionChanged` when another entry is picked.
"""

from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.gui.domain import docs
from xtouch_daemon.gui.domain.clipboard import Tables, parse_tables, tables_text
from xtouch_daemon.gui.quick.forms.context import FormContext, forms_of
from xtouch_daemon.gui.quick.models import KeyedListModel
from xtouch_daemon.gui.quick.pages import usage
from xtouch_daemon.gui.quick.pages.base import PageBackend
from xtouch_daemon.gui.quick.pages.channels_support import ID, NO_ID, PaneShare, clipboard_text, set_clipboard_text

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.app import App


class EntryPageBackend(PageBackend):
    """See the module."""

    PANE = ""
    """The name the share of the width of the list is kept under."""
    HINT = ""
    """The line under the title of the page."""
    HINT_PAGE = ""
    """The page of the documentation the line links to."""
    PASTE: tuple[str, ...] = ()
    """The sections of the document a paste may add."""

    selectionChanged = pyqtSignal(arguments=[])
    inspectorChanged = pyqtSignal(arguments=[])
    idProblemChanged = pyqtSignal(arguments=[])
    renameRequested = pyqtSignal(arguments=[])
    """The id of the entry picked should get the keyboard focus, its text selected (F2)."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.editor = app.editor
        self.context: FormContext = forms_of(app)
        self._pane = PaneShare(self.PANE, self)
        self._entries = KeyedListModel(self)
        self._inspector: dict[str, Any] = {}
        self._id_problem = ""
        self._list_focused = False

    # -- what a page decides --------------------------------------------------------------------------------------

    def current_key(self) -> str:
        """The key of the entry picked in the list, "" for none."""
        raise NotImplementedError

    def has_entry(self) -> bool:
        """Whether the entry picked is one of your own (a built-in pool has no id to rename, nothing to remove)."""
        raise NotImplementedError

    def start_text(self) -> str:
        """What the page says while the file has nothing to show yet, "" for nothing."""
        return ""

    def _pick(self, key: str) -> None:
        """An entry of the list (not a title) was clicked."""
        raise NotImplementedError

    def _picked_id(self) -> str:
        raise NotImplementedError

    def _id_taken(self, new: str) -> bool:
        raise NotImplementedError

    def _rename_picked(self, new: str) -> None:
        """Picks the entry under its new id and renames it in the document."""
        raise NotImplementedError

    def _remove_picked(self) -> None:
        raise NotImplementedError

    def _picked_table(self) -> Tables:
        """The entry picked as tables to copy; none for what is not one of your own."""
        raise NotImplementedError

    def _select_added(self, path: tuple[str, ...]) -> None:
        """Picks the first of the entries a paste or a duplicate added (its path in the document)."""
        raise NotImplementedError

    def add_menu_sections(self) -> list[dict[str, Any]]:
        """The sections of the menu Add."""
        raise NotImplementedError

    def add_action(self, action: str) -> None:
        """Adds what an entry of the menu Add stands for."""
        raise NotImplementedError

    # -- what QML reads -------------------------------------------------------------------------------------------

    @pyqtProperty(QObject, constant=True)
    def entries(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The list of the page: a `KeyedListModel` of titles and entries."""
        return self._entries

    @pyqtProperty(QObject, constant=True)
    def tools(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The helpers of the forms (help as rich text, used-by)."""
        return self.context

    @pyqtProperty(QObject, constant=True)
    def pane(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The share of the width of the list, kept for the next start."""
        return self._pane

    @pyqtProperty(str, constant=True)
    def hint(self) -> str:  # pyright: ignore[reportRedeclaration]
        """The line under the title of the page."""
        return self.HINT

    @pyqtProperty(str, constant=True)
    def hintLink(self) -> str:  # pyright: ignore[reportRedeclaration]
        """Where the documentation explains the page."""
        return docs.page_link(self.HINT_PAGE) or ""

    @pyqtProperty(str, notify=inspectorChanged)
    def start(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What the page says while the file has nothing to show yet, "" for nothing."""
        return self.start_text()

    @pyqtProperty(str, notify=selectionChanged)
    def current(self) -> str:  # pyright: ignore[reportRedeclaration]
        """The key of the entry picked, "" for none."""
        return self.current_key()

    @pyqtProperty(int, notify=selectionChanged)
    def currentIndex(self) -> int:  # pyright: ignore[reportRedeclaration]
        """The row of the entry picked in the list, -1 for none."""
        keys = self._entries.keys()
        return keys.index(self.current) if self.current in keys else -1

    @pyqtProperty(bool, notify=inspectorChanged)
    def canEdit(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """Whether the entry picked can be duplicated and removed."""
        return self.has_entry()

    @pyqtProperty("QVariantMap", notify=inspectorChanged)
    def inspector(self) -> dict[str, Any]:  # pyright: ignore[reportRedeclaration]
        """What the right of the page shows of the entry picked; every key is always there."""
        return self._inspector

    @pyqtProperty(str, notify=idProblemChanged)
    def idProblem(self) -> str:  # pyright: ignore[reportRedeclaration]
        """Why the id typed can't be the id, "" while it can."""
        return self._id_problem

    @pyqtSlot("QStringList", str, result="QVariantMap")
    def usedBy(self, where: list[str], none: str) -> dict[str, Any]:
        """Where the entry is used, for `UsedBy` (see `usage.used_by`)."""
        return usage.used_by(where, none)

    @pyqtSlot("QVariantList", result="QVariantList")
    def historyBars(self, history: list[Any]) -> list[Any]:
        """The bars of the last day of a state, for `HistoryBars` (see `usage.history_bars`)."""
        return usage.history_bars([(float(at), bool(on)) for at, on in history], self.context.clock())

    # -- picking --------------------------------------------------------------------------------------------------

    @pyqtSlot(str)
    def pick(self, key: str) -> None:
        """An entry of the list was clicked (its key)."""
        if not key.startswith("header:"):
            self._pick(key)

    @pyqtSlot(int)
    def step(self, direction: int) -> None:
        """The next (or previous) entry of the list: the arrow keys; the titles of the groups are skipped."""
        keys = [key for key in self._entries.keys() if not key.startswith("header:")]  # noqa: SIM118
        if self.current in keys:
            self.pick(keys[max(0, min(len(keys) - 1, keys.index(self.current) + direction))])

    # -- adding, copying and removing -----------------------------------------------------------------------------

    @pyqtSlot(result="QVariantList")
    def addEntries(self) -> list[dict[str, Any]]:
        """The menu Add."""
        return self.add_menu_sections()

    @pyqtSlot(str)
    def add(self, action: str) -> None:
        """An entry of the menu Add (its action)."""
        self.add_action(action)

    @pyqtSlot()
    def remove(self) -> None:
        """Removes the entry picked, if it is one of your own."""
        if self.has_entry():
            self._remove_picked()

    @pyqtSlot()
    def duplicate(self) -> None:
        """A copy of the entry picked, with an id after its own."""
        self._add(self._picked_table())

    def _add(self, tables: Tables) -> int:
        """Adds the tables, picks the first one; how many."""
        added = self.editor.add_tables(tables)
        if added:
            self._select_added(added[0])
        return len(added)

    # -- renaming -------------------------------------------------------------------------------------------------

    @pyqtSlot(str, result=bool)  # pyright: ignore[reportArgumentType]
    def rename(self, new: str) -> bool:
        """Another id for the entry picked (what names it follows); False if it can't."""
        if not self.has_entry():
            return False
        if new == self._picked_id():
            self._set_id_problem("")
            return True
        if not ID.fullmatch(new) or self._id_taken(new):
            self._set_id_problem(NO_ID.format(new))
            return False
        self._set_id_problem("")
        self._rename_picked(new)
        return True

    def _set_id_problem(self, text: str) -> None:
        if text != self._id_problem:
            self._id_problem = text
            self.idProblemChanged.emit()

    # -- the Edit menu --------------------------------------------------------------------------------------------

    @pyqtSlot(bool)
    def listFocus(self, focused: bool) -> None:
        """The list got or lost the keyboard focus: the Edit menu works on its entry."""
        if focused != self._list_focused:
            self._list_focused = focused
            self.editableChanged.emit()

    def editable_actions(self) -> list[str]:
        if not self._list_focused:
            return []
        if not self.has_entry():
            return ["paste"]
        return ["cut", "copy", "paste", "duplicate", "remove", "rename"]

    @pyqtSlot(str)
    def edit(self, action: str) -> None:
        if action == "paste":
            self._add(parse_tables(clipboard_text(), self.PASTE))
        elif not self.has_entry():
            return
        elif action in ("copy", "cut"):
            set_clipboard_text(tables_text(self._picked_table()))
            if action == "cut":
                self.remove()
        elif action == "duplicate":
            self.duplicate()
        elif action == "remove":
            self.remove()
        elif action == "rename":
            self.renameRequested.emit()
