"""
Simulate on the page Slots: the button and its tip, the what-if the cards show while it runs, the what-ifs of the bar
and the popover of a state. `Simulate` is `page.simulation`; the page has the slots QML calls and passes them on.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from xtouch_daemon.gui.domain.simulate import Inputs, WhatIf
from xtouch_daemon.gui.quick.pages.slots_simulate import (
    SIMULATE_TIP,
    counted,
    state_popover,
    unknown_state,
    what_if_rows,
    with_mode,
)
from xtouch_daemon.live.messages import SetMode, SetOverride

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.pages.slots import SlotsPage


class Simulate:
    """See the module."""

    def __init__(self, page: SlotsPage) -> None:
        self.page = page
        self.what_if: WhatIf | None = None
        """What Simulate shows, None while the cards show what the daemon tells."""
        self.start: WhatIf | None = None
        """Where Simulate started: reality, as the daemon told it then (see `WhatIf.of_live`)."""
        self.button: tuple[bool, str] = (False, "")
        """Whether the button Simulate works, and its tip."""
        self._actions: dict[str, Callable[[], None]] = {}

    def show_button(self) -> None:
        """Simulate needs a file without problems and a daemon with a twin for it; the button says what is missing."""
        page = self.page
        config = page.editor.validation.config
        reason = page.live.simulate_unavailable()
        if config is None:
            tip = "Only for a file without problems"
        elif reason is not None:
            tip = f"{reason.why}\n\n{SIMULATE_TIP}"
        else:
            tip = SIMULATE_TIP
        state = ((config is not None and reason is None) or self.what_if is not None, tip)
        if state != self.button:
            self.button = state
            page.barChanged.emit()

    def _now(self) -> WhatIf:
        """Reality as a what-if, as the daemon tells it: where Simulate starts."""
        snapshot = self.page.live.snapshot()
        return WhatIf.of_live(snapshot.slots if snapshot is not None else None)

    def toggle(self, on: bool) -> None:
        """The button Simulate was clicked."""
        self.run(self._now() if on else None)

    def run(self, what_if: WhatIf | None) -> None:
        """Shows what the slots would show in `what_if`; None goes back to what the daemon tells."""
        page = self.page
        config = page.editor.validation.config
        if config is None or (what_if is not None and page.live.simulate_unavailable() is not None):
            what_if = None
        if what_if is None or self.what_if is None:
            # where it starts: reality, as the daemon tells it when it opens
            self.start = self._now() if what_if is not None else None
        was = self.what_if is not None
        self.what_if = what_if
        if config is not None and what_if is not None:
            inputs = Inputs.of(config.slots)
            groups = what_if_rows(inputs, what_if, self.start or WhatIf())
            for group in page.what_if_groups:
                group.show(groups[group.title])
        if was != (what_if is not None):
            page.simulatedChanged.emit()
        page.shown_live = None
        self.show_button()
        page.show_live(page.live.snapshot())
        page.simulated.emit()

    def toggle_what_if(self, name: str, flip: bool) -> None:
        if self.what_if is not None:
            self.run(self.what_if.toggled(name, flip))

    def set_mode(self, mode: str) -> None:
        if self.what_if is not None and mode != self.what_if.mode:
            self.run(with_mode(self.what_if, mode))

    def set_count(self, name: str, value: int) -> None:
        if self.what_if is not None:
            self.run(counted(self.what_if, name, value))

    def state_info(self, name: str) -> dict[str, Any]:
        """
        What the popover of a state says: the state as the daemon tells it, its override (real: the device and Home
        Assistant follow it) and what the slots would show with it the other way (Simulate: nothing changes).
        """
        snapshot = self.page.live.snapshot()
        if snapshot is None or snapshot.slots is None:
            self._actions = {}
            return unknown_state(name)
        info, self._actions = state_popover(snapshot.slots, name, self.override, self.run)
        return info

    def state_action(self, action: str) -> None:
        """An action of the popover of a state (of `state_info`)."""
        found = self._actions.get(action)
        if found is not None:
            found()

    def override(self, name: str, value: str) -> None:
        """Asks the daemon to override a state, or to pick a mode (`auto`: the rules decide again)."""
        page = self.page
        if page.editor.document.get(("state", name, "mode")):
            page.live.request(SetMode(name if value == "on" else "auto"))
        else:
            page.live.request(SetOverride(name, value))
