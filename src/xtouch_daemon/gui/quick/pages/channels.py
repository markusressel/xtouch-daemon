"""
The page Channels for QML: the channels of the file and the pools (`[pool.apps]`, `[pool.people]`, ...) in a list with
their lines and marks (type, where it is used, problems, sound), and the form of the one picked, with Add, Duplicate
and Remove. Everything the page decides is here: what the list shows (`channels_list`), the forms and their previews
(`channels_forms`), which entry the Edit menu works on, the rename. QML shows it and animates it.

The window hooks in with `show_live(snapshot)` (the sound of the channels), `show_channel(name)` and `show_pool(name)`
(a slot opens its channel), and the context of the forms (`forms_of(app)`: the sound server, the daemon).
"""

from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.gui.domain.changes import Change, Scope
from xtouch_daemon.gui.domain.clipboard import Tables
from xtouch_daemon.gui.domain.slots_document import OptionPath
from xtouch_daemon.gui.quick.forms.form import Form
from xtouch_daemon.gui.quick.pages.channels_forms import FORM_KEYS, ChannelForms
from xtouch_daemon.gui.quick.pages.channels_forms import form_key as key_for
from xtouch_daemon.gui.quick.pages.channels_inspector import inspector_info
from xtouch_daemon.gui.quick.pages.channels_list import (
    POOLS,
    START,
    add_menu,
    custom_pools,
    key_of,
    list_rows,
    path_of,
)
from xtouch_daemon.gui.quick.pages.entries import EntryPageBackend
from xtouch_daemon.gui.quick.pages.sound import sounding
from xtouch_daemon.live.messages import Snapshot
from xtouch_daemon.slots.model import BUILT_IN

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.app import App


class ChannelsPage(EntryPageBackend):
    """See the module. `selection` is `("channel", id)` or `("pool", id)`."""

    PREBUILD_AFTER_MS: int | None = 1000
    """Milliseconds after the page shows before the forms are made in the background (see `prebuild`); None: only when
    they show."""

    PANE = "channels"
    HINT = "What a strip can control. Slots show them (see Slots), states can depend on them."
    HINT_PAGE = "channels"
    PASTE = ("channel", "pool")

    prebuiltChanged = pyqtSignal(arguments=[])
    shownFormChanged = pyqtSignal(arguments=[])

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.forms = ChannelForms(self.context, self)
        self.selection: OptionPath = POOLS[0]
        first = next(iter(self.values.get("channel", {})), None)
        if first is not None:
            self.selection = ("channel", first)
        self._prebuilt: list[str] = []
        self._queue: list[str] = []
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._prebuild_next)
        self.editor.changed.connect(self._changed)
        self._show()

    # -- what QML reads -------------------------------------------------------------------------------------------

    @pyqtProperty("QStringList", constant=True)
    def formKeys(self) -> list[str]:  # pyright: ignore[reportRedeclaration]
        """The keys of all forms: one per type of channel and per kind of pool."""
        return list(FORM_KEYS)

    @pyqtProperty("QStringList", notify=prebuiltChanged)
    def prebuilt(self) -> list[str]:  # pyright: ignore[reportRedeclaration]
        """The keys of the forms made in the background so far."""
        return self._prebuilt

    @pyqtSlot(str, result=QObject)  # pyright: ignore[reportArgumentType]
    def formOf(self, key: str) -> Form:
        """The form of `key` (made the first time); `FormView` shows it."""
        return self.forms.form(key)

    @pyqtSlot(str, result=QObject)  # pyright: ignore[reportArgumentType]
    def partModel(self, part: str) -> QObject:
        """The preview of a part of the strip beside the options about it."""
        model = self.forms.partModel(part)
        self.forms.play(self.form_key)
        return model

    @pyqtProperty(QObject, notify=shownFormChanged)
    def shownForm(self) -> Form:  # pyright: ignore[reportRedeclaration]
        """The form of the entry picked: its problems that no row shows are the `rest` of it."""
        return self.forms.form(self.form_key)

    def current_key(self) -> str:
        return key_of(self.selection)

    def has_entry(self) -> bool:
        return self.selection not in POOLS

    def start_text(self) -> str:
        return START if not self.channels else ""

    @property
    def values(self) -> dict[str, Any]:
        return self.editor.document.values

    @property
    def channels(self) -> dict[str, Any]:
        return self.values.get("channel", {})

    @property
    def form_key(self) -> str:
        return key_for(self.selection, self.values)

    # -- the document ---------------------------------------------------------------------------------------------

    def _changed(self, change: Change) -> None:
        if change.touches(Scope.CHANNELS):
            self._show()
        else:
            self._show_list()
            self._show_inspector()
        self.forms.play(self.form_key)
        self.editableChanged.emit()

    def _show(self) -> None:
        """After a change of the channels: the selection still there (or the first pool), the list, the form."""
        section, name = self.selection[:2]
        if self.selection not in POOLS and name not in (self.channels if section == "channel" else self.pools):
            self.selection = POOLS[0]
        self._show_list()
        self._show_inspector()
        self.selectionChanged.emit()
        self.forms.form(self.form_key).retarget(tuple(str(part) for part in self.selection))
        self.forms.play(self.form_key)
        self.editableChanged.emit()

    @property
    def pools(self) -> dict[str, Any]:
        return custom_pools(self.values)

    def _show_list(self) -> None:
        self._entries.show(list_rows(self.values, self.editor.validation))

    def _show_inspector(self) -> None:
        inspector = inspector_info(self.selection, self.form_key, self.values, self.start_text())
        if inspector["formKey"] != self._inspector.get("formKey"):
            self.shownFormChanged.emit()
        if inspector != self._inspector:
            self._inspector = inspector
            self.inspectorChanged.emit()

    # -- picking --------------------------------------------------------------------------------------------------

    def select(self, selection: OptionPath) -> None:
        """Shows a channel (`("channel", <id>)`) or a pool (`("pool", <id>)`)."""
        self.selection = (str(selection[0]), str(selection[1]))
        self._set_id_problem("")
        self._show()

    def _pick(self, key: str) -> None:
        self.select(path_of(key))

    def show_channel(self, name: str) -> None:
        """A slot opens its channel."""
        if name in self.channels:
            self.select(("channel", name))

    def show_pool(self, name: str) -> None:
        if name in BUILT_IN or name in self.pools:
            self.select(("pool", name))

    @pyqtSlot("QVariantList")
    def reveal(self, path: list[str]) -> None:
        """Shows the option at `path` (`["channel", "browser", "color"]`): picks its entry, focuses the row."""
        if len(path) < 2 or path[0] not in ("channel", "pool"):
            return
        section, name = str(path[0]), str(path[1])
        if (section, name) not in POOLS and name not in (self.channels if section == "channel" else self.pools):
            return
        self.select((section, name))
        if len(path) > 2:
            form = self.forms.form(self.form_key)
            QTimer.singleShot(0, lambda: form.reveal(str(path[2])))

    def show_live(self, snapshot: Snapshot | None) -> None:
        """The channels that have sound move in the list."""
        sounding().show(snapshot.sounding if snapshot is not None else ())

    # -- the forms in the background ------------------------------------------------------------------------------

    @pyqtSlot()
    def prebuild(self) -> None:
        """
        Makes the forms in the background, one each time the window has nothing else to do: those of the types in
        the file first. A form takes a moment to make; made before, it shows at once on the first click.
        """
        if self.PREBUILD_AFTER_MS is None or self._queue:
            return
        used = {str(channel.get("type", "apps")) for channel in self.channels.values() if isinstance(channel, dict)}
        self._queue = sorted(FORM_KEYS, key=lambda key: key not in used)
        self._timer.start(self.PREBUILD_AFTER_MS)

    def _prebuild_next(self) -> None:
        while self._queue and self._queue[0] in self._prebuilt:
            self._queue.pop(0)
        if not self._queue:
            return
        key = self._queue.pop(0)
        self.forms.form(key)
        self._prebuilt = [*self._prebuilt, key]
        self.prebuiltChanged.emit()
        self._timer.start(0)

    # -- adding and removing --------------------------------------------------------------------------------------

    def add_menu_sections(self) -> list[dict[str, Any]]:
        """The menu Add: the types, the devices of the sound server now, the pools."""
        return add_menu(self.context.audio())

    def add_action(self, action: str) -> None:
        """An entry of the menu Add: `type:<type>`, `device:<output|input>:<name>`, `pool:<kind>`."""
        what, _, rest = action.partition(":")
        if what == "type":
            self.add_channel(rest)
        elif what == "device":
            kind, _, name = rest.partition(":")
            self.add_channel(kind, {"device": name})
        elif what == "pool":
            self.add_pool(rest or None)

    def add_channel(self, channel_type: str, options: dict[str, Any] | None = None) -> None:
        self.select(("channel", self.editor.add_channel(channel_type, options)))

    def add_pool(self, kind: str | None = None) -> None:
        self.select(("pool", self.editor.add_pool(kind)))

    def _remove_picked(self) -> None:
        if self.selection[0] == "pool":
            self.editor.remove_pool(str(self.selection[1]))
        else:
            self.editor.remove_channel(str(self.selection[1]))

    def _picked_table(self) -> Tables:
        """The channel or pool of your own picked, as tables to copy; none for a built-in pool."""
        if self.selection in POOLS:
            return {}
        section, name = self.selection[:2]
        return {str(section): {str(name): self.editor.document.get(self.selection)}}

    def _select_added(self, path: tuple[str, ...]) -> None:
        self.select((path[0], path[1]))

    # -- renaming -------------------------------------------------------------------------------------------------

    def _picked_id(self) -> str:
        return str(self.selection[1])

    def _id_taken(self, new: str) -> bool:
        return new in self.channels or new in self.pools or new in BUILT_IN

    def _rename_picked(self, new: str) -> None:
        section, name = self.selection[0], str(self.selection[1])
        self.selection = (section, new)
        if section == "pool":
            self.editor.rename_pool(name, new)
        else:
            self.editor.rename_channel(name, new)
