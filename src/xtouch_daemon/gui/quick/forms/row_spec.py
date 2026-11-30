"""
The description of one row of a form (`RowSpec`): its option, and where the option is and what it suggests beyond
what the model says. The forms of the pages make their rows from these.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from xtouch_daemon.gui.domain.schema import Option
from xtouch_daemon.gui.domain.slots_document import OptionPath
from xtouch_daemon.gui.quick.forms.buttons import ButtonLogic
from xtouch_daemon.gui.quick.forms.suggestions import Suggest, TableSuggest

SEQUENCES = ("startup", "shutdown")
"""The previews of a sequence of `[device]` (all 8 strips, above the options); the others are of a part of a strip."""


@dataclass
class RowSpec:
    """One row of a form: its option, and where the option is and what it suggests, beyond what the model says."""

    option: Option
    path: OptionPath | None = None
    """Where the option is in the document, by default the base of the form and its name."""
    suggest: Suggest | TableSuggest | None = None
    """What a text, a list or the columns of a table suggest."""
    placeholder: Callable[[], str] | None = None
    """What an unset option takes where that is no plain default, e.g. `none: the fader stays down`."""
    link: str | None = None
    """The page of the documentation "Learn more" opens."""
    names: tuple[str, ...] = ()
    """The options of the document the row edits (their problems are the row's), by default its own."""
    inherited: str | None = None
    """Where an unset value comes from when it is no default, e.g. "As on the channel" at a place."""
    resettable: bool = True
    group: str = ""
    """The heading the row stands under, e.g. "Buttons"; rows with the same one are together."""
    get: Callable[[], Any] | None = None
    """Reads the value, for a row that is not one option (the devices, the meter); None: unset."""
    put: Callable[[Any], None] | None = None
    """Writes the value (None: unsets), for such a row."""
    buttons: ButtonLogic | None = None
    channels: Callable[[], list[str]] = list
    """The `custom` channels a part of `[controls]` can set."""
    nothing: str | None = None
    """What the suggestions say without any."""
    preview: str = ""
    """
    The part of the strip (`encoder`, `display`, `buttons`, `fader`) a preview of this row's group shows, or the
    sequence (`startup`, `shutdown`, see `SEQUENCES`).
    """
    title: str = ""
    """The name of the row where it is not the option's, e.g. "LCD line" for `lcd` in `[controls]`."""
    icon: str = ""
    """The icon before the name of the row (the options of the settings have one, see `setting_icons`)."""
    reset_tip: str = ""
    """What the reset button says, where "Back to the default" is not what it does."""

    @property
    def name(self) -> str:
        return self.option.name


def unset_text(inherited: str | None, value: object, before: str = "default: ") -> str:
    """What a field shows while unset: `default: <value>`, or where it comes from with its value."""
    if inherited is None:
        return "" if value is None else f"{before}{value}"
    return f"{inherited}: {value}" if value else inherited
