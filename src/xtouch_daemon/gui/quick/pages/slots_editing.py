"""
Editing the candidates of the page Slots: add, remove, move, change what a candidate shows or when, and the entries
of the Edit menu (cut, copy, paste, duplicate, remove, rename) for the card that has the keyboard focus.
`CandidateEdits` is `page.editing`; the page has the slots QML calls and passes them on.
"""

from typing import TYPE_CHECKING

from PyQt6.QtGui import QGuiApplication

from xtouch_daemon.gui.domain.changes import Change, Scope
from xtouch_daemon.gui.domain.clipboard import candidates_text, parse_candidates
from xtouch_daemon.gui.domain.slot_stacks import Row, place_options, rows, stack_value
from xtouch_daemon.gui.quick.pages.slots_cards import added, inserted, moved, removed

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.pages.slots import SlotsPage


class CandidateEdits:
    """See the module."""

    def __init__(self, page: SlotsPage) -> None:
        self.page = page
        self.focused = 0
        """The slot whose card has the keyboard focus, 0 for none."""

    def put(self, slot: int, stack: list[Row]) -> None:
        """Writes the candidates of a slot into the document (no candidate removes the slot)."""
        value = stack_value(stack)
        if value is None:
            self.page.editor.document.unset(("slots", str(slot)))
        else:
            self.page.editor.document.set(("slots", str(slot)), value)

    def _write(self, slot: int, stack: list[Row], candidate: int | None) -> None:
        page = self.page
        self.put(slot, stack)
        was = (page.picked_slot, page.picked_candidate, page.picked_end)
        page.picked_slot, page.picked_candidate, page.picked_end = slot, candidate, False
        page.editor.edited(Change(Scope.SLOTS, ("slots", str(slot))))
        page.announce(was)

    def _picked_in(self, slot: int) -> int | None:
        """The candidate picked in `slot`, None for none (or when another slot is picked)."""
        return self.page.picked_candidate if slot == self.page.picked_slot else None

    def add(self, slot: int) -> None:
        """A new candidate at the end of the stack: `auto` (Ctrl+Up moves it up)."""
        stack, candidate = added(rows(self.page.values, slot))
        self._write(slot, stack, candidate)

    def remove(self, slot: int) -> None:
        """Removes the candidate picked in the slot; nothing while none is (never one the user did not pick)."""
        stack = rows(self.page.values, slot)
        picked = self._picked_in(slot)
        if picked is not None and picked < len(stack):
            self._write(slot, *removed(stack, picked))

    def reorder(self, slot: int, source: int, target: int) -> None:
        """Moves the candidate `source` of a slot to `target` (dragged, or with Ctrl+Up/Down); it stays picked."""
        stack = moved(rows(self.page.values, slot), source, target)
        if stack is not None:
            # the rows of the card move (they slide), then the rest of the document is shown
            self.page.slot_cards[slot - 1].model.move(source, target)
            self._write(slot, stack, target)

    def move_candidate(self, slot: int, step: int) -> None:
        """Ctrl+Up/Down: the candidate picked one place up (-1) or down (1); the end of the rail and the ends stay."""
        picked = self._picked_in(slot)
        if picked is not None and not self.page.picked_end:
            self.reorder(slot, picked, picked + step)

    def _insert(self, slot: int, candidates: list[Row]) -> None:
        """Puts candidates after the one picked in the slot (at the end when none is), picks the first."""
        if candidates:
            stack, first = inserted(rows(self.page.values, slot), candidates, self._picked_in(slot))
            self._write(slot, stack, first)

    def set_shows(self, text: str) -> None:
        """What the candidate picked shows (from the field Shows)."""
        page = self.page
        if page.picked_candidate is None:
            return
        candidate = rows(page.values, page.picked_slot)[page.picked_candidate]
        show = text.strip()
        if show and show != candidate.show:
            self._replace(Row(show, candidate.when, candidate.options))

    def set_when(self, text: str) -> None:
        """The condition of the candidate picked (from the field When)."""
        page = self.page
        if page.picked_candidate is None:
            return
        candidate = rows(page.values, page.picked_slot)[page.picked_candidate]
        when = text.strip()
        if when != candidate.when:
            self._replace(Row(candidate.show, when, candidate.options))

    def _replace(self, candidate: Row) -> None:
        page = self.page
        assert page.picked_candidate is not None
        stack = rows(page.values, page.picked_slot)
        # options that the new place does not take go
        allowed = place_options(candidate.show, page.values)
        stack[page.picked_candidate] = Row(
            candidate.show, candidate.when, {key: value for key, value in candidate.options.items() if key in allowed}
        )
        self._write(page.picked_slot, stack, page.picked_candidate)

    # -- the Edit menu --------------------------------------------------------------------------------------------

    def focus(self, slot: int, focused: bool) -> bool:
        """The list of a card got or lost the keyboard focus; whether the entries of the Edit menu changed with it."""
        focus = slot if focused else 0 if self.focused == slot else self.focused
        if focus == self.focused:
            return False
        self.focused = focus
        return True

    def _focused_candidate(self) -> Row | None:
        """The candidate picked in the card that has the focus, None for none."""
        page = self.page
        if self.focused == 0 or self.focused != page.picked_slot or page.picked_candidate is None:
            return None
        return rows(page.values, page.picked_slot)[page.picked_candidate]

    def editable_actions(self) -> list[str]:
        if self.focused == 0:
            return []
        actions = ["paste"]
        if self._focused_candidate() is not None:
            actions = ["cut", "copy", "paste", "duplicate", "remove", "rename"]
        return actions

    def edit(self, action: str) -> None:
        candidate = self._focused_candidate()
        if action == "paste" and self.focused:
            text = QGuiApplication.clipboard().text()  # pyright: ignore[reportOptionalMemberAccess]
            self._insert(self.focused, parse_candidates(text))
        elif candidate is None:
            return
        elif action in ("copy", "cut"):
            QGuiApplication.clipboard().setText(candidates_text([candidate]))  # pyright: ignore[reportOptionalMemberAccess]
            if action == "cut":
                self.remove(self.page.picked_slot)
        elif action == "duplicate":
            self._insert(self.page.picked_slot, [candidate])
        elif action == "remove":
            self.remove(self.page.picked_slot)
        elif action == "rename":
            # a candidate has no id: the focus goes to what it shows
            self.page.focusShows.emit()
