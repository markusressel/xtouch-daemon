"""
The page States for QML: the modes, then the other states, in a list with a dot for what the daemon says right now,
and on the right what the one picked is: a mode or a state, its sources or a condition (never both), its delays, what
the daemon says about it (since when, from which source), its override and the last day. The forms of its options are in
`states_form`, the words and the rows of the list in `states_data`; QML shows it and animates it.

The window hooks in with `show_live(snapshot)` (the dots, the override) and `live` (`StatesLive`: the latest snapshot
and a way to send a request to the daemon). The question that comes with switching a state between sources and a
condition is answered on the page (`switchQuestion`, `confirmSwitch`, `cancelSwitch`).
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.gui.domain import docs
from xtouch_daemon.gui.domain.changes import Change, Scope
from xtouch_daemon.gui.domain.clipboard import Tables
from xtouch_daemon.gui.domain.states import ordered
from xtouch_daemon.gui.quick.pages.entries import EntryPageBackend
from xtouch_daemon.gui.quick.pages.states_data import (
    DELAYS,
    HINT,
    MODE_ONLY,
    SOURCES,
    SWITCHES,
    TEMPLATES,
    add_menu,
    is_set,
    list_rows,
    source_menu,
)
from xtouch_daemon.gui.quick.pages.states_form import StateForm, state_forms
from xtouch_daemon.gui.quick.pages.states_inspector import NO_QUESTION, inspector_info, live_info, switch_question
from xtouch_daemon.live.messages import Request, SetMode, SetOverride, Snapshot
from xtouch_daemon.slots.model import DEFAULT

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.app import App


@dataclass
class StatesLive:
    """What the page reaches outside of itself: the window sets them (`StatesPage.live`); tests give fakes."""

    snapshot: Callable[[], Snapshot | None] = lambda: None
    """The last snapshot of the daemon, None without one."""
    request: Callable[[Request], bool] = lambda _: False
    """Sends a request to the daemon (an override, a mode picked); False without a daemon."""


class StatesPage(EntryPageBackend):
    """See the module. `selection` is the name of the state picked, None while there is none."""

    PANE = "states"
    HINT = HINT
    HINT_PAGE = "states"
    PASTE = ("state",)

    liveChanged = pyqtSignal(arguments=[])
    questionChanged = pyqtSignal(arguments=[])
    whenRequested = pyqtSignal(arguments=[])
    """The field of the condition should get the keyboard focus."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.live = StatesLive()
        extra = app.deps.extra.get("states_live")
        if isinstance(extra, StatesLive):
            self.live = extra
        self.selection: str | None = None
        self.arranged: str | None = None
        """The state the form was last arranged for: another one closes the delays again and forgets added sources."""
        self.added: set[str] = set()
        """Sources added to the state shown that have no value yet."""
        self.composed: dict[str, bool] = {}
        """States set to Condition (or Sources) that have neither a condition nor sources yet."""
        self.delays_open = False
        self._live = live_info(None, None, False)
        self._shown_values: tuple[bool, ...] | None = None
        self._question = dict(NO_QUESTION)
        self._pending: tuple[bool, list[str]] | None = None
        self._when_wanted = False
        self.mode_form, self.sources_form, self.delays_form = state_forms(
            self.context, self._shows, lambda: ("state", self.selection or "")
        )
        for form in self.forms:
            form.edited.connect(self._edited)
        self.editor.changed.connect(self._changed)
        self._show()

    @property
    def forms(self) -> tuple[StateForm, StateForm, StateForm]:
        return self.mode_form, self.sources_form, self.delays_form

    # -- what QML reads -------------------------------------------------------------------------------------------

    @pyqtProperty(QObject, constant=True)
    def modeForm(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The form of `label` and `priority`, shown for a mode."""
        return self.mode_form

    @pyqtProperty(QObject, constant=True)
    def sourcesForm(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The form of the sources: those the state has, or that were just added."""
        return self.sources_form

    @pyqtProperty(QObject, constant=True)
    def delaysForm(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The form of the delays and `persist`: shown while the section is open."""
        return self.delays_form

    @pyqtProperty(str, constant=True)
    def conditionLink(self) -> str:  # pyright: ignore[reportRedeclaration]
        return docs.guide_link("conditions")

    @pyqtProperty("QVariantMap", notify=liveChanged)
    def liveInfo(self) -> dict[str, Any]:  # pyright: ignore[reportRedeclaration]
        """What the daemon says about the state: `text`, the override `segments`, the `history` of the last day."""
        return self._live

    @pyqtProperty("QVariantMap", notify=questionChanged)
    def switchQuestion(self) -> dict[str, Any]:  # pyright: ignore[reportRedeclaration]
        """The question about switching between sources and a condition (`open`, `title`, `text` as rich text)."""
        return self._question

    def current_key(self) -> str:
        return self.selection or ""

    def has_entry(self) -> bool:
        return self.selection is not None

    @property
    def states(self) -> dict[str, Any]:
        return self.editor.document.get(("state",), {})

    def _state(self, name: str | None = None) -> dict[str, Any]:
        found = self.states.get(name or self.selection or "")
        return found if isinstance(found, dict) else {}

    def _shows(self, option: str) -> bool:
        """Whether the row of `option` shows: label and priority of a mode, a source that is set, open delays."""
        state = self._state()
        if option in MODE_ONLY:
            return bool(state.get("mode"))
        if option in SOURCES:
            return is_set(state.get(option)) or option in self.added
        return self.delays_open

    # -- the document ---------------------------------------------------------------------------------------------

    def _changed(self, change: Change) -> None:
        if change.touches(Scope.STATES):
            self._show()
        else:
            # the forms show their own values; what shows of the state beside them may change
            self._show_list()
            self._show_inspector()
            self._show_live()
        self.editableChanged.emit()

    def _show(self) -> None:
        """After a change of the states: the state picked is still there (or the first one), everything shows."""
        names = ordered(self.states)
        if self.selection not in names:
            self.selection = names[0] if names else None
        name = self.selection
        if name != self.arranged:
            # another state: its delays open if it has any, sources added to the last one are gone
            self.arranged = name
            self.added = set()
            self.delays_open = name is not None and any(self._state(name).get(delay) is not None for delay in DELAYS)
            self._set_id_problem("")
        for form in self.forms:
            form.retarget(("state", name or ""))
        self._show_list()
        self._arrange()
        self.selectionChanged.emit()
        self.editableChanged.emit()

    def _arrange(self) -> None:
        """What fits the state shown: mode or not, sources or a condition, which rows show."""
        for form in self.forms:
            form.refresh()
        self._show_inspector()
        self._show_live()

    def _show_list(self) -> None:
        self._entries.show(list_rows(self.states, self.editor.validation, self.live.snapshot()))

    def _show_inspector(self) -> None:
        name = self.selection
        inspector = inspector_info(
            name,
            self.states,
            self.editor.document.values,
            self.editor.validation,
            added=self.added,
            composed=self.composed.get(name or "", False),
            delays_open=self.delays_open,
        )
        if inspector != self._inspector:
            self._inspector = inspector
            self.inspectorChanged.emit()

    def _show_live(self) -> None:
        """What the daemon says about the state, and its override (of a mode: whether it was picked by hand)."""
        live = live_info(self.live.snapshot(), self.selection, bool(self._state().get("mode")))
        if live != self._live:
            self._live = live
            self.liveChanged.emit()

    def show_live(self, snapshot: Snapshot | None) -> None:
        """The dots of the list, only when a value changed (the live view tells 20 times a second), the override."""
        values = tuple(state.value for state in snapshot.slots.states) if snapshot and snapshot.slots else None
        if values != self._shown_values:
            self._shown_values = values
            self._show_list()
        self._show_live()

    # -- picking --------------------------------------------------------------------------------------------------

    def select(self, name: str) -> None:
        self.selection = name
        self._show()

    def _pick(self, key: str) -> None:
        if key in self.states:
            self.select(key)

    def show_state(self, name: str) -> None:
        if name in self.states:
            self.select(name)

    @pyqtSlot("QVariantList")
    def reveal(self, path: list[str]) -> None:
        """Shows the option at `path` (`["state", "call", "delay_on"]`): picks its state, opens it, focuses the row."""
        if len(path) < 2 or path[0] != "state" or path[1] not in self.states:
            return
        self.select(str(path[1]))
        if len(path) < 3:
            return
        option = str(path[2])
        if option == "when":
            self.composed[self.selection or ""] = True
            self._arrange()
            self._ask_for_when()
            return
        if option in DELAYS:
            self.delays_open = True
        if option in SOURCES:
            self.added.add(option)
        self._arrange()
        form = self.mode_form if option in MODE_ONLY else self.sources_form if option in SOURCES else self.delays_form
        QTimer.singleShot(0, lambda: form.reveal(option))

    # -- adding and removing --------------------------------------------------------------------------------------

    def add_menu_sections(self) -> list[dict[str, Any]]:
        return add_menu()

    def add_action(self, action: str) -> None:
        """An entry of the menu Add: `kind:mode`, `kind:state` or `template:<id>`."""
        what, _, rest = action.partition(":")
        if what == "kind":
            self.add_state(mode=rest == "mode")
        elif what == "template":
            for _text, name, mode, options, _detail in TEMPLATES:
                if name == rest:
                    self.add_state(mode, name, dict(options))

    def add_state(self, mode: bool, name: str | None = None, options: dict[str, Any] | None = None) -> None:
        self.select(self.editor.add_state(mode, name, options))

    def _remove_picked(self) -> None:
        if self.selection is not None:
            self.editor.remove_state(self.selection)

    def _picked_table(self) -> Tables:
        """The state picked, as tables to copy; none without one."""
        if self.selection is None:
            return {}
        return {"state": {self.selection: self.editor.document.get(("state", self.selection)) or {}}}

    def _select_added(self, path: tuple[str, ...]) -> None:
        self.select(path[1])

    # -- renaming -------------------------------------------------------------------------------------------------

    def _picked_id(self) -> str:
        return self.selection or ""

    def _id_taken(self, new: str) -> bool:
        return new in self.states or new == DEFAULT

    def _rename_picked(self, new: str) -> None:
        name = self.selection or ""
        self.selection = new
        self.editor.rename_state(name, new)

    # -- the form -------------------------------------------------------------------------------------------------

    @pyqtSlot(bool)
    def setMode(self, mode: bool) -> None:
        """A mode, or a state: a state has no label and no priority, so they go."""
        name = self.selection
        if name is None:
            return
        document = self.editor.document
        if mode:
            document.set(("state", name, "mode"), True)
        else:
            for option in ("mode", *MODE_ONLY):
                document.unset(("state", name, option))
        self.editor.edited(Change(Scope.STATES))

    @pyqtSlot(bool)
    def setComposed(self, composed: bool) -> None:
        """On while a condition holds, or while sources are on: what the other way had goes, after a question."""
        name = self.selection
        if name is None:
            return
        state = self._state(name)
        dropped = [source for source in SOURCES if source in state] if composed else ["when"] * ("when" in state)
        if dropped:
            self._question = switch_question(composed, state, dropped)
            self._pending = (composed, dropped)
            self.questionChanged.emit()
            self._arrange()
        else:
            self._switch(composed, dropped)

    @pyqtSlot()
    def confirmSwitch(self) -> None:
        pending, self._pending = self._pending, None
        if pending is not None:
            self._clear_question()
            self._switch(*pending)

    @pyqtSlot()
    def cancelSwitch(self) -> None:
        """The question was answered with Cancel: the old choice stays."""
        if self._pending is not None:
            self._pending = None
            self._clear_question()
            self._arrange()

    def _clear_question(self) -> None:
        if self._question["open"]:
            self._question = dict(NO_QUESTION)
            self.questionChanged.emit()

    def _switch(self, composed: bool, dropped: list[str]) -> None:
        name = self.selection
        assert name is not None
        self.composed[name] = composed
        self.added = set()
        for option in dropped:
            self.editor.document.unset(("state", name, option))
        if dropped:
            self.editor.edited(Change(Scope.STATES))
        else:
            self._arrange()
        if composed:
            self._ask_for_when()

    def _ask_for_when(self) -> None:
        """The field of the condition should get the focus; a page that is not made yet does it when it is."""
        self._when_wanted = True
        self.whenRequested.emit()

    @pyqtSlot(result=bool)  # pyright: ignore[reportArgumentType]
    def takeWhenRequest(self) -> bool:
        """Whether the field of the condition was asked for and has not taken the focus yet; the request is done."""
        wanted, self._when_wanted = self._when_wanted, False
        return wanted

    @pyqtSlot(result="QVariantList")
    def sourceEntries(self) -> list[dict[str, Any]]:
        """The menu Add source: the sources the state does not show yet."""
        state = self._state()
        return source_menu([source for source in SOURCES if is_set(state.get(source)) or source in self.added])

    @pyqtSlot(str)
    def addSource(self, source: str) -> None:
        name = self.selection
        if name is None or source not in SOURCES:
            return
        if source in SWITCHES:
            # a switch is the source once it is on: nothing else to fill in
            self.editor.document.set(("state", name, source), True)
            self.editor.edited(Change(Scope.VALUE, ("state", name, source)))
        else:
            self.added.add(source)
        self._arrange()

    def _edited(self, option: str) -> None:
        """A field of a form changed the document: a source that was removed is not just added any more."""
        if option in SOURCES and self._state().get(option) is None:
            self.added.discard(option)
            self._arrange()

    @pyqtSlot(bool)
    def setDelaysOpen(self, open: bool) -> None:
        if open != self.delays_open:
            self.delays_open = open
            self._arrange()

    @pyqtSlot(str)
    def setWhen(self, text: str) -> None:
        """The condition was typed: nothing is unset."""
        name = self.selection
        if name is None:
            return
        when = text.strip()
        if when == str(self._state(name).get("when") or ""):
            return
        self.composed[name] = True
        if when:
            self.editor.document.set(("state", name, "when"), when)
        else:
            self.editor.document.unset(("state", name, "when"))
        self.editor.edited(Change(Scope.VALUE, ("state", name, "when")))

    # -- the daemon -----------------------------------------------------------------------------------------------

    @pyqtSlot(str)
    def override(self, value: str) -> None:
        """Asks the daemon to override the state, or to pick the mode (`auto`: the rules decide again)."""
        name = self.selection
        if name is None:
            return
        if self._state(name).get("mode"):
            self.live.request(SetMode(name if value == "on" else "auto"))
        else:
            self.live.request(SetOverride(name, value))
