"""
The place of the candidate picked on the page Slots: the option rows of its form ("Look in slot N", the strip the
candidate shows on). `PlaceRows` is `page.place`; the page shows its form as `placeForm`.
"""

from typing import TYPE_CHECKING, Any

from xtouch_daemon.gui.domain.slot_controls import modes_and_states
from xtouch_daemon.gui.domain.slot_stacks import Row, rows
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.forms.places import place_specs

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.pages.slots import SlotsPage


class PlaceRows:
    """See the module."""

    def __init__(self, page: SlotsPage) -> None:
        self.page = page
        self._form: Form | None = None

    def form(self) -> Form:
        """The form of the place, made when it is first needed (the context of the forms is made after the pages)."""
        if self._form is None:
            self._form = Form(forms_of(self.page.app))
        return self._form

    def option(self, name: str) -> Any:
        """An option of the place of the candidate picked (None for none)."""
        page = self.page
        if page.picked_candidate is None:
            return None
        stack = rows(page.values, page.picked_slot)
        return stack[page.picked_candidate].options.get(name) if page.picked_candidate < len(stack) else None

    def set_option(self, name: str, value: Any) -> None:
        """Sets an option of the place of the candidate picked (None removes it); the form edits through this."""
        page = self.page
        if page.picked_candidate is None:
            return
        stack = rows(page.values, page.picked_slot)
        candidate = stack[page.picked_candidate]
        options = {key: each for key, each in candidate.options.items() if key != name}
        if value is not None:
            options[name] = value
        stack[page.picked_candidate] = Row(candidate.show, candidate.when, options)
        page.editing.put(page.picked_slot, stack)

    def clear(self) -> None:
        if self._form is not None:
            self._form.set_specs([])

    def show(self, place: dict[str, Any]) -> None:
        """The rows of the place of the candidate picked: they change in place while it is the same kind of place."""
        page = self.page
        origin = page.place_origin
        if origin is None or page.picked_candidate is None or not place.get("form"):
            self.clear()
            return
        form = self.form()
        form.strip = place["strip"]
        form.base = ("slots", str(page.picked_slot), page.picked_candidate)
        form.set_specs(
            place_specs(
                origin,
                page.picked_slot,
                place["strip"],
                frozenset(place["allowed"]),
                place["pick"],
                self.option,
                self.set_option,
                lambda: modes_and_states(page.values),
            )
        )
