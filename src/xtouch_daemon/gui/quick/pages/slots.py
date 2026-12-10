"""
The page Slots for QML: the state bar and Simulate, a card per slot with its candidates on a rail, and the inspector
of the slot and the candidate picked (or the overview while nothing is). QML only shows them and moves.

What the page needs from outside (the live view of the daemon, the twin, the sound server) is a `Live`: the window
sets `SlotsPage.live` and calls `show_live(snapshot)` for each snapshot of the daemon.

The page shows (the cards, the inspector, the bar) and picks. Three helpers hold the rest, and the page passes the
slots QML calls on to them: `page.editing` (`slots_editing.py`: the candidates and the Edit menu), `page.place`
(`slots_place.py`: the option rows of the place) and `page.simulation` (`slots_what_if.py`: Simulate and the states).
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.gui.domain.changes import Change, Scope
from xtouch_daemon.gui.domain.places import Origin, Source
from xtouch_daemon.gui.domain.simulate import WhatIf
from xtouch_daemon.gui.domain.slot_stacks import (
    Row,
    ends_dark,
    member_summary,
    reasons,
    rows,
    why_steps,
)
from xtouch_daemon.gui.domain.slots_document import Validation
from xtouch_daemon.gui.domain.status import Reason
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.models import KeyedListModel
from xtouch_daemon.gui.quick.pages import slots_condition, slots_sound
from xtouch_daemon.gui.quick.pages.base import PageBackend
from xtouch_daemon.gui.quick.pages.channels_support import PaneShare
from xtouch_daemon.gui.quick.pages.slots_cards import SlotCard
from xtouch_daemon.gui.quick.pages.slots_controls import SlotControls
from xtouch_daemon.gui.quick.pages.slots_data import card_rows, crumb_rows, overview_row, why_rows, why_tone
from xtouch_daemon.gui.quick.pages.slots_editing import CandidateEdits
from xtouch_daemon.gui.quick.pages.slots_holds import NO_HOLD, coming_up, hold_info, line_hold
from xtouch_daemon.gui.quick.pages.slots_inspector import (
    NO_PLACE,
    candidate_heading,
    candidate_info,
    finished,
    hint_info,
    problem_text,
    why_info,
)
from xtouch_daemon.gui.quick.pages.slots_place import PlaceRows
from xtouch_daemon.gui.quick.pages.slots_simulate import (
    WhatIfGroup,
    state_rows,
)
from xtouch_daemon.gui.quick.pages.slots_what_if import Simulate
from xtouch_daemon.gui.quick.pages.sound import sounding
from xtouch_daemon.gui.quick.settings import load_split
from xtouch_daemon.hardware import protocol
from xtouch_daemon.live.messages import Request, SlotsState, SlotView, Snapshot

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.app import App

CARDS_SHARE = 0.55
"""The share of the width the cards have until the handle is dragged: the inspector has the rest."""
TICK_MS = 1000
"""How often the seconds left of the timers show anew, while one runs."""
GROUPS = ("Mode", "States", "Channels", "Pools")
"""The groups of what-ifs, in the order they show."""

slots_condition.register()
slots_sound.register()


@dataclass
class Live:
    """What the page reaches outside of itself: the window sets them (`SlotsPage.live`); tests give fakes."""

    snapshot: Callable[[], Snapshot | None] = lambda: None
    """The last snapshot of the daemon, None without one."""
    request: Callable[[Request], bool] = lambda _: False
    """Sends a request to the daemon (`live.send`)."""
    twin_slots: Callable[[], SlotsState | None] = lambda: None
    """The slots of the virtual twin of the window (the preview in the GUI)."""
    simulate_unavailable: Callable[[], Reason | None] = lambda: None
    """Why Simulate can't run, None when it can."""
    shows_twin: Callable[[], bool] = lambda: False
    """Whether the drawing of the device shows the twin."""
    audio: Callable[[], AudioState] = AudioState
    """The sound server as the window last read it."""
    clock: Callable[[], float] = time.time
    """The wall clock (a Unix time) the timers of the holds count down against."""
    show_channel: Callable[[str], None] | None = None
    """Opens a channel on the page Channels (by default: shows that page)."""
    show_pool: Callable[[str], None] | None = None
    extra: dict[str, Any] = field(default_factory=dict[str, Any])


class SlotsPage(PageBackend):
    slotChanged = pyqtSignal(arguments=[])
    candidateChanged = pyqtSignal(arguments=[])
    simulatedChanged = pyqtSignal(arguments=[])
    simulated = pyqtSignal(arguments=[])
    """Simulate started, changed or ended: the virtual twin runs `what_if` (see `TwinSession`), or ends."""
    inspectorChanged = pyqtSignal(arguments=[])
    barChanged = pyqtSignal(arguments=[])
    scrollRequested = pyqtSignal(int, arguments=["slot"])
    """The card of a slot should be in view (a strip of the drawing was clicked)."""
    focusRequested = pyqtSignal(int, arguments=["slot"])
    """The list of the card of a slot gets the keyboard focus."""
    shownEdit = pyqtSignal(arguments=[])
    focusShows = pyqtSignal(arguments=[])
    """The field Shows of the inspector should get the focus (F2) and select its text."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.live = Live()
        extra = app.deps.extra.get("slots_live")
        if isinstance(extra, Live):
            self.live = extra
        self.editor = app.editor
        self.picked_slot = 0
        self.picked_candidate: int | None = None
        self.picked_end = False
        self.shown_live: object = None
        self._note = ""
        self.slot_cards = [SlotCard(number, self) for number in range(1, protocol.STRIPS + 1)]
        self._states = KeyedListModel(self)
        self.what_if_groups = [WhatIfGroup(title, self) for title in GROUPS]
        self._crumbs = KeyedListModel(self)
        self._why = KeyedListModel(self)
        self._overview = KeyedListModel(self)
        self._coming = KeyedListModel(self)
        self._hold_reasons = KeyedListModel(self)
        self._ticker = QTimer(self)
        self._ticker.setInterval(TICK_MS)
        self._ticker.timeout.connect(self.tick)
        self.place = PlaceRows(self)
        self.editing = CandidateEdits(self)
        self.simulation = Simulate(self)
        self._controls = SlotControls(self.editor, lambda: forms_of(app), self)
        self._inspector = finished({})
        self._pane = PaneShare("slots", self)
        if load_split("slots") is None:
            self._pane.share = CARDS_SHARE
        self.place_origin: Origin | None = None
        self.editor.changed.connect(self._changed)
        self._show()

    # -- what QML reads -------------------------------------------------------------------------------------------

    @pyqtProperty(int, notify=slotChanged)
    def slot(self) -> int:  # pyright: ignore[reportIncompatibleMethodOverride]
        """The slot picked (1..8), 0 for none: the drawing of the device marks its strip."""
        return self.picked_slot

    @pyqtProperty(int, notify=candidateChanged)
    def candidate(self) -> int:  # pyright: ignore[reportRedeclaration]
        """The candidate picked of the slot, -1 for none."""
        return -1 if self.picked_candidate is None else self.picked_candidate

    @pyqtProperty(bool, notify=candidateChanged)
    def end(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """The row that is no candidate is picked: the dark end of the rail, or `auto` of an empty slot."""
        return self.picked_end

    @pyqtProperty("QVariantList", constant=True)
    def cards(self) -> list[SlotCard]:  # pyright: ignore[reportRedeclaration]
        return list(self.slot_cards)

    @pyqtProperty(QObject, constant=True)
    def stateButtons(self) -> KeyedListModel:  # pyright: ignore[reportRedeclaration]
        return self._states

    @pyqtProperty("QVariantList", constant=True)
    def whatIfGroups(self) -> list[WhatIfGroup]:  # pyright: ignore[reportRedeclaration]
        return list(self.what_if_groups)

    @pyqtProperty(QObject, constant=True)
    def crumbs(self) -> KeyedListModel:  # pyright: ignore[reportRedeclaration]
        return self._crumbs

    @pyqtProperty(QObject, constant=True)
    def whySteps(self) -> KeyedListModel:  # pyright: ignore[reportRedeclaration]
        return self._why

    @pyqtProperty(QObject, constant=True)
    def overview(self) -> KeyedListModel:  # pyright: ignore[reportRedeclaration]
        return self._overview

    @pyqtProperty(QObject, constant=True)
    def comingUp(self) -> KeyedListModel:  # pyright: ignore[reportRedeclaration]
        """The timers that run, soonest first."""
        return self._coming

    @pyqtProperty(QObject, constant=True)
    def holdReasons(self) -> KeyedListModel:  # pyright: ignore[reportRedeclaration]
        """What holds what the picked slot shows."""
        return self._hold_reasons

    @pyqtProperty(QObject, constant=True)
    def controls(self) -> SlotControls:  # pyright: ignore[reportRedeclaration]
        return self._controls

    @pyqtProperty(QObject, constant=True)
    def pane(self) -> PaneShare:  # pyright: ignore[reportRedeclaration]
        """The share of the width of the cards, kept for the next start."""
        return self._pane

    @pyqtProperty("QVariantMap", notify=inspectorChanged)
    def inspector(self) -> dict[str, Any]:  # pyright: ignore[reportRedeclaration]
        """What the inspector shows: see `_show_inspector`."""
        return self._inspector

    @pyqtProperty(bool, notify=simulatedChanged)
    def simulating(self) -> bool:  # pyright: ignore[reportRedeclaration]
        return self.what_if is not None

    @pyqtProperty(bool, notify=barChanged)
    def simulateEnabled(self) -> bool:  # pyright: ignore[reportRedeclaration]
        return self.simulation.button[0]

    @pyqtProperty(str, notify=barChanged)
    def simulateTip(self) -> str:  # pyright: ignore[reportRedeclaration]
        return self.simulation.button[1]

    @pyqtProperty(str, notify=barChanged)
    def deviceNote(self) -> str:  # pyright: ignore[reportRedeclaration]
        """Where Simulate shows (the place of the preview), beside the what-ifs."""
        return self._note

    @pyqtProperty(str, constant=True)
    def entries(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What the list of the page holds, for the Edit menu."""
        return "candidates"

    # -- the document ---------------------------------------------------------------------------------------------

    def _changed(self, change: Change) -> None:
        """The document changed: shows what it touches."""
        if change.scope is Scope.VALUE and change.path[:1] in (("slots",), ("controls",)):
            # an option of the place or of the controls, from a row of the inspector: it shows it already
            self._show_cards()
            self._show_problems()
        else:
            self._show()

    def _show(self) -> None:
        config = self.editor.validation.config
        if self.what_if is not None and config is None:
            self.simulation.run(None)
        self.simulation.show_button()
        self._show_state_bar()
        self._show_cards()
        self._show_inspector()

    @property
    def what_if(self) -> WhatIf | None:
        """What Simulate shows, None while the cards show what the daemon tells."""
        return self.simulation.what_if

    @property
    def values(self) -> dict[str, Any]:
        return self.editor.document.values

    def shown_slots(self, snapshot: Snapshot | None = None) -> SlotsState | None:
        """
        What the cards show: the slots of what the drawing shows, the twin's or the device's. The device's stay until
        the twin tells its first slots (as the drawing does), so the cards do not go dark while the preview starts.
        """
        snapshot = snapshot if snapshot is not None else self.live.snapshot()
        twin = self.live.twin_slots() if self.live.shows_twin() else None
        if twin is not None:
            return twin
        return snapshot.slots if snapshot is not None else None

    def _views(self) -> dict[int, SlotView]:
        slots = self.shown_slots()
        return {view.slot: view for view in slots.slots} if slots is not None else {}

    def _dark(self, slot: int) -> bool:
        """Whether the strip of `slot` is dark: none of its candidates has anything to show (as the daemon tells)."""
        view = self._views().get(slot)
        return view is not None and (view.candidate is None or (view.pool is not None and view.member is None))

    # -- the bar --------------------------------------------------------------------------------------------------

    def _show_state_bar(self) -> None:
        self.shown_live = None
        self.show_live(self.live.snapshot())

    def show_place(self, note: str) -> None:
        """Where Simulate shows (the place of the preview): the note in its bar."""
        if note != self._note:
            # the twin's slots instead of the device's, or back
            self.shown_live = None
            self._note = note
            self.barChanged.emit()

    def show_live(self, snapshot: Snapshot | None) -> None:
        """
        The states in the bar (the device's: the bar picks its mode and overrides), and the dot on the candidates the
        drawing shows (the device's, or the preview's), when they changed.
        """
        sounding().show(snapshot.sounding if snapshot is not None else ())
        self.simulation.show_button()
        slots = self.shown_slots(snapshot)
        real = snapshot.slots if snapshot is not None else None
        live = (
            (*((state.name, state.value, state.override) for state in real.states), real.mode_pick)
            if real is not None
            else None,
            tuple(view.candidate for view in slots.slots) if slots is not None else None,
            self._hold_fingerprint(slots),
        )
        if live == self.shown_live:
            return
        self.shown_live = live
        self._arm_ticker()
        self._states.show(state_rows(self.editor.document, real))
        self._show_cards()
        self._show_why()
        if self.picked_slot == 0:
            self._show_overview()
        else:
            # the dot on the candidate shown, and the end of the rail while the strip is dark
            stack = rows(self.values, self.picked_slot)
            self._show_crumbs(stack)
            self._show_hint(stack)

    @staticmethod
    def _hold_fingerprint(slots: SlotsState | None) -> object:
        """What of the slots the holds show: it changes with them, so the page shows them anew."""
        if slots is None:
            return None
        return (
            tuple((view.hold, view.then) for view in slots.slots),
            slots.holds,
            tuple(state.pending for state in slots.states),
        )

    def _arm_ticker(self) -> None:
        """The seconds left count down while a timer runs (and only then)."""
        running = any(row["timer"]["left"] > 0 for _key, row in coming_up(self.shown_slots(), self.live.clock()))
        if running and not self._ticker.isActive():
            self._ticker.start()
        elif not running:
            self._ticker.stop()

    def tick(self) -> None:
        """A second passed: the seconds left show anew."""
        self._arm_ticker()
        if self.picked_slot == 0:
            self._show_overview()
        else:
            self._show_why()

    # -- the cards ------------------------------------------------------------------------------------------------

    def _end_row(self, slot: int) -> int:
        """The row of a card that is no candidate (the dark end, or `auto` of an empty slot), -1 for none."""
        count = len(rows(self.values, slot))
        return count if ends_dark(rows(self.values, slot)) or not count else -1

    def _show_cards(self) -> None:
        live = self._views()
        audio = self.live.audio()
        for slot, card in enumerate(self.slot_cards, start=1):
            view = live.get(slot)
            candidates = rows(self.values, slot)
            shown_candidate = view.candidate if view is not None else None
            member = member_summary(view, audio, self.shown_slots())
            # a pool with nothing to hand out (or no candidate at all): none of them shows, the strip is dark
            dark = self._dark(slot)
            if dark:
                shown_candidate = None
            reached = len(candidates) if dark else shown_candidate
            why = reasons(candidates, reached, view.why if view is not None else (), self.values)
            card.model.show(card_rows(candidates, shown_candidate, why, self.values, dark, member))
            end_row = self._end_row(slot)
            current = -1
            if (
                slot == self.picked_slot
                and self.picked_candidate is not None
                and self.picked_candidate < len(candidates)
            ):
                current = self.picked_candidate
            elif slot == self.picked_slot and self.picked_end:
                # gone only with the candidates that make it (see `ends_dark`)
                self.picked_end = end_row >= 0
                current = end_row
            problems = self.editor.validation.at("slots", str(slot)) + self.editor.validation.at("controls", str(slot))
            card.show(
                current, slot == self.picked_slot, "\n".join(str(problem) for problem in problems), len(candidates)
            )

    # -- the inspector --------------------------------------------------------------------------------------------

    def _show_inspector(self) -> None:
        self._show_problems_of_controls()
        if self.picked_slot == 0:
            self._show_overview()
            self.place.clear()
            self._set_inspector({})
            return
        stack = rows(self.values, self.picked_slot)
        if self.picked_candidate is not None and self.picked_candidate >= len(stack):
            self.picked_candidate = len(stack) - 1 if stack else None
        self._controls.show_slot(self.picked_slot)
        self._show_crumbs(stack)
        self.place_origin = None
        info: dict[str, Any] = {
            "mode": "slot",
            # a colon when the crumbs of the candidates follow it
            "title": f"Slot {self.picked_slot}" + (":" if self._crumbs.rowCount() else ""),
            "hasCandidate": self.picked_candidate is not None,
            **candidate_heading(self.picked_candidate, stack),
            **self._why_info(),
            **self._hint_info(stack),
        }
        if self.picked_candidate is not None:
            channel = self.editor.document.get(("channel", stack[self.picked_candidate].show))
            shown, self.place_origin = candidate_info(
                self.values, channel, self.picked_slot, stack[self.picked_candidate], self.shown_slots()
            )
            info.update(shown)
        place = info.get("place", NO_PLACE)
        self.place.show(place)
        info["problem"] = problem_text(self.editor.validation, self.picked_slot, self.picked_candidate, place)
        self._set_inspector(info)

    def _set_inspector(self, info: dict[str, Any]) -> None:
        """Shows `info` as the whole inspector: what it leaves out is as `BLANK` has it."""
        info = finished(info)
        if info != self._inspector:
            self._inspector = info
            self.inspectorChanged.emit()

    def _show_why(self) -> None:
        if self.picked_slot:
            self._set_inspector({**self._inspector, **self._why_info()})

    def _why_info(self) -> dict[str, Any]:
        """Why the slot shows what it shows, a step a line (`xtouch-daemon why <slot>`); only with a daemon."""
        live = self.shown_slots()
        view = self._views().get(self.picked_slot) if live is not None else None
        steps = why_steps(view.why) if view is not None else ()
        twin_shown = self.live.shows_twin() and self.live.twin_slots() is not None
        heading = "What if" if self.what_if is not None else "Preview" if twin_shown else "Now"
        self._why.show(why_rows(steps))
        holds, reasons = hold_info(view, self.live.clock()) if view is not None else (NO_HOLD, [])
        self._hold_reasons.show(reasons)
        return {**why_info(live, not steps, self.picked_slot, heading, why_tone(steps).value), **holds}

    def _show_crumbs(self, stack: list[Row]) -> None:
        """`Slot 3: 1 games › 2 apps › dark`: the candidates in order, the one picked marked, the one shown dotted."""
        view = self._views().get(self.picked_slot)
        shown = view.candidate if view is not None else None
        # the candidate it came to, which has nothing for it: the strip is dark
        dark = view is not None and view.pool is not None and view.member is None
        self._crumbs.show(
            crumb_rows(
                stack,
                self.picked_candidate,
                shown,
                dark,
                self.picked_end,
                self._dark(self.picked_slot),
                ends_dark(stack),
            )
        )

    def _show_hint(self, stack: list[Row]) -> None:
        self._set_inspector({**self._inspector, **self._hint_info(stack)})

    def _hint_info(self, stack: list[Row]) -> dict[str, Any]:
        return hint_info(self.picked_slot, stack, self.picked_candidate, self.picked_end, self._dark(self.picked_slot))

    def _show_overview(self) -> None:
        """A line for each slot: what it shows now (while the daemon tells it), its candidates and its problems."""
        live = self.shown_slots()
        views = self._views()
        now = self.live.clock()
        lines: list[tuple[str, dict[str, Any]]] = []
        for slot in range(1, protocol.STRIPS + 1):
            problems = len(
                self.editor.validation.at("slots", str(slot)) + self.editor.validation.at("controls", str(slot))
            )
            view = views.get(slot) if live is not None else None
            steps = why_steps(view.why) if view is not None else ()
            key, line = overview_row(slot, len(rows(self.values, slot)), problems, steps)
            lines.append((key, {**line, **line_hold(view, now)}))
        self._overview.show(lines)
        self._coming.show(coming_up(live, now))

    def _show_problems(self) -> None:
        self.show_problems(self.editor.validation)

    def _show_problems_of_controls(self) -> None:
        if self.picked_slot:
            self._controls.show_problems(self.editor.validation)

    def show_problems(self, validation: Validation) -> None:
        """The problems of the document, on the cards, in the inspector and in the controls."""
        self._controls.show_problems(validation)
        if self.picked_slot == 0:
            self._show_overview()
            return
        problem = problem_text(
            self.editor.validation, self.picked_slot, self.picked_candidate, self._inspector["place"]
        )
        if problem != self._inspector["problem"]:
            self._set_inspector({**self._inspector, "problem": problem})

    # -- picking --------------------------------------------------------------------------------------------------

    def pick(self, slot: int, candidate: int | None, end: bool = False) -> None:
        was = (self.picked_slot, self.picked_candidate, self.picked_end)
        self.picked_slot, self.picked_candidate, self.picked_end = slot, candidate, end
        self._show_cards()
        self._show_inspector()
        self.announce(was)

    def announce(self, was: tuple[int, int | None, bool] | None) -> None:
        if was is None or was[0] != self.picked_slot:
            self.slotChanged.emit()
        if was is None or was[1:] != (self.picked_candidate, self.picked_end):
            self.candidateChanged.emit()

    @pyqtSlot(int)
    def selectSlot(self, slot: int) -> None:  # pyright: ignore[reportIncompatibleMethodOverride]
        """
        A strip of the drawing was clicked: its card, with the candidate the device shows, or the end of the rail
        while the strip is dark. 0 picks nothing.
        """
        if not 1 <= slot <= protocol.STRIPS:
            self.unpick()
            return
        view = self._views().get(slot)
        count = len(rows(self.values, slot))
        candidate = view.candidate if view is not None and view.candidate is not None else 0 if count else None
        # the end of the rail while the strip is dark: it shows that
        end = self._dark(slot) and self._end_row(slot) >= 0
        self.pick(slot, None if end else candidate, end)
        # the focus stays where it is (on the drawing, whose arrow keys pick the next strip)
        self.scrollRequested.emit(slot)

    @pyqtSlot(int, int)
    def pickRow(self, slot: int, row: int) -> None:
        """A row of a card was clicked, or reached with the keys: a candidate, or the row that is none."""
        if not 1 <= slot <= protocol.STRIPS or row < 0:
            return
        count = len(rows(self.values, slot))
        end = row >= count
        if end and self._end_row(slot) < 0:
            return
        self.pick(slot, None if end else row, end)

    @pyqtSlot(int, int)
    def pickStep(self, slot: int, step: int) -> None:
        """Up/Down on a card: the row `step` above (-1) or under (1) the one picked, which stays where the card ends."""
        card = self.slot_cards[slot - 1] if 1 <= slot <= protocol.STRIPS else None
        if card is not None and card.current >= 0 and 0 <= card.current + step < len(card.model.rows):
            self.pickRow(slot, card.current + step)

    @pyqtSlot(int)
    def pickSlot(self, slot: int) -> None:
        """The card of a slot was clicked beside its candidates: the slot alone, with no candidate."""
        self.pick(slot, None)
        self.focusRequested.emit(slot)

    @pyqtSlot()
    def unpick(self) -> None:
        """Nothing picked: no card is outlined, none has a row highlighted, the overview shows."""
        self.pick(0, None)

    @pyqtSlot(int)
    def pickCrumb(self, row: int) -> None:
        """A crumb picks its row of the card; the one picked, clicked again, picks the slot alone."""
        if self.picked_slot == 0:
            return
        if self._crumbs.rows and 0 <= row < len(self._crumbs.rows) and self._crumbs.rows[row][1]["picked"]:
            self.pickSlot(self.picked_slot)
        else:
            self.pickRow(self.picked_slot, row)

    @pyqtSlot()
    def editOrigin(self) -> None:
        """Opens the channel or the pool the candidate picked shows on the page Channels."""
        place = self.place_origin
        if place is None:
            return
        opener = self.live.show_channel if place.source is Source.CHANNEL else self.live.show_pool
        if opener is not None:
            opener(place.show)
        self.app.showPage("channels")

    @pyqtSlot("QVariantList")
    def reveal(self, path: list[str]) -> None:
        """Shows the option at `path` of the document: picks its slot (and candidate) of `slots` and `controls`."""
        if len(path) >= 2 and path[0] in ("slots", "controls") and path[1].isdigit():
            slot = int(path[1])
            if 1 <= slot <= protocol.STRIPS:
                if path[0] == "slots" and len(path) >= 3 and path[2].isdigit():
                    self.pickRow(slot, int(path[2]))
                else:
                    self.pickSlot(slot)
                self.scrollRequested.emit(slot)

    # -- editing (see `CandidateEdits`) ---------------------------------------------------------------------------

    @pyqtSlot(int)
    def add(self, slot: int) -> None:
        """A new candidate at the end of the stack."""
        self.editing.add(slot)

    @pyqtSlot(int)
    def remove(self, slot: int) -> None:
        """Removes the candidate picked in the slot; nothing while none is."""
        self.editing.remove(slot)

    @pyqtSlot(int, int, int)
    def reorder(self, slot: int, source: int, target: int) -> None:
        """Moves the candidate `source` of a slot to `target`."""
        self.editing.reorder(slot, source, target)

    @pyqtSlot(int, int)
    def moveCandidate(self, slot: int, step: int) -> None:
        """Ctrl+Up/Down: the candidate picked one place up (-1) or down (1)."""
        self.editing.move_candidate(slot, step)

    @pyqtSlot(str)
    def setShows(self, text: str) -> None:
        """What the candidate picked shows (from the field Shows)."""
        self.editing.set_shows(text)

    @pyqtSlot(str)
    def setWhen(self, text: str) -> None:
        """The condition of the candidate picked (from the field When)."""
        self.editing.set_when(text)

    @pyqtSlot(int, bool)
    def cardFocus(self, slot: int, focused: bool) -> None:
        """The list of a card got or lost the keyboard focus: the Edit menu works on its candidates."""
        if self.editing.focus(slot, focused):
            self.editableChanged.emit()

    def editable_actions(self) -> list[str]:
        return self.editing.editable_actions()

    @pyqtSlot(str)
    def edit(self, action: str) -> None:
        self.editing.edit(action)

    @pyqtProperty(QObject, constant=True)
    def placeForm(self) -> Form:  # pyright: ignore[reportRedeclaration]
        """The option rows of the place of the candidate picked ("Look in slot N")."""
        return self.place.form()

    # -- Simulate and the states of the bar (see `Simulate`) -------------------------------------------------------

    def simulate(self, what_if: WhatIf | None) -> None:
        """Shows what the slots would show in `what_if`; None goes back to what the daemon tells."""
        self.simulation.run(what_if)

    @pyqtSlot(bool)
    def toggleSimulate(self, on: bool) -> None:
        """The button Simulate was clicked."""
        self.simulation.toggle(on)

    @pyqtSlot(str, bool)
    def whatIfToggle(self, name: str, flip: bool) -> None:
        self.simulation.toggle_what_if(name, flip)

    @pyqtSlot(str)
    def whatIfMode(self, mode: str) -> None:
        self.simulation.set_mode(mode)

    @pyqtSlot(str, int)
    def whatIfCount(self, name: str, value: int) -> None:
        self.simulation.set_count(name, value)

    @pyqtSlot(str, result="QVariantMap")
    def stateInfo(self, name: str) -> dict[str, Any]:
        """What the popover of a state says (see `Simulate.state_info`)."""
        return self.simulation.state_info(name)

    @pyqtSlot(str)
    def stateAction(self, action: str) -> None:
        """An action of the popover of a state (of `stateInfo`)."""
        self.simulation.state_action(action)
