"""
What the forms of the window share: the sound server (for the suggestions), the daemon's live view (for people and
devices it remembers), the entities of Home Assistant, and the helpers QML calls (the help as rich text, the file
dialog, the typed data of a service). One `FormContext` per `App`; `forms_of(app)` finds or makes it.
"""

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]
from PyQt6.QtWidgets import QFileDialog

from xtouch_daemon.audio.model import DISCONNECTED, AudioState
from xtouch_daemon.gui.domain import mapping
from xtouch_daemon.gui.domain.commands import command_text
from xtouch_daemon.gui.domain.entities import data_text, parse_data
from xtouch_daemon.gui.domain.places import program_text
from xtouch_daemon.gui.domain.schema import chips_of
from xtouch_daemon.gui.quick.forms import entity_table, tables
from xtouch_daemon.gui.quick.forms.binding import with_feed
from xtouch_daemon.gui.quick.forms.entity_source import EntitySource
from xtouch_daemon.gui.quick.forms.help import colors_of, help_html
from xtouch_daemon.gui.quick.forms.suggestions import choice_lines
from xtouch_daemon.gui.quick.forms.tables import HANDLE_TIP
from xtouch_daemon.gui.quick.window.audio_loader import AudioLoader
from xtouch_daemon.live.messages import KnownDevice, Request, Snapshot

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.app import App

log = logging.getLogger(__name__)


WORDS: dict[str, str] = {
    "secretNote": "It is saved as plain text in the configuration file.",
    "settings": "Settings",
    "resetTip": "Back to the default",
    "nothingToPick": "Nothing to pick",
    "notBound": "not bound",
    "customChannel": "a custom channel",
    "dragTip": HANDLE_TIP,
    "showSecret": "Show it",
    "hideSecret": "Hide it",
}
"""The texts the fields of the forms show on their own (their buttons, tips and empty states)."""


class FormContext(QObject):
    """See the module. The window gives it the sound server and the live view (`set_audio`, `snapshot`, ...)."""

    audioChanged = pyqtSignal(arguments=[])
    entitiesChanged = pyqtSignal(arguments=[])
    """The entities of Home Assistant, or why there are none, changed."""
    suggestionsChanged = pyqtSignal(arguments=[])
    """What the fields suggest (the sound server or the entities) changed: open lists make themselves again."""
    settingsWanted = pyqtSignal(arguments=[])
    """A field of an entity asks for the page of the settings of Home Assistant."""

    def __init__(self, app: App) -> None:
        super().__init__(app)  # pyright: ignore[reportArgumentType]  (PyQt6 types the parent as Self)
        self.app = app
        self.editor = app.editor
        self._audio: AudioState = DISCONNECTED
        self._audio_asked = False
        self.snapshot: Callable[[], Snapshot | None] = lambda: None
        """The latest snapshot of the daemon, None without one."""
        self.known: Callable[[], tuple[KnownDevice, ...]] = tuple
        """The devices the daemon remembers."""
        self.send: Callable[[Request], None] = lambda message: None
        """Sends a message to the daemon."""
        self.clock: Callable[[], float] = time.time
        self.choose_file: Callable[[str, str], str] = self._file_dialog
        """Asks for a file (title, where to start), "" for none; tests replace it."""
        document = app.editor.document
        self.entity_source = EntitySource(lambda: document.get(("homeassistant",)), app.deps.read_entities)
        self.entity_source.changed.connect(self.entitiesChanged)
        self.audioChanged.connect(self.suggestionsChanged)
        self.entitiesChanged.connect(self.suggestionsChanged)
        self.entity_source.settings_wanted.connect(self.settingsWanted)
        self._loader: AudioLoader | None = None

    # -- the sound server -----------------------------------------------------------------------------------------

    def audio(self) -> AudioState:
        """What the sound server has: read once in a thread the first time it is asked, until the window sets it."""
        if not self._audio_asked:
            self._audio_asked = True
            self._loader = AudioLoader(self.app.deps.read_audio)
            self._loader.loaded.connect(self.set_audio)
            self._loader.failed.connect(lambda message: log.info("The forms read no sound server: %s", message))
            self._loader.load()
        return self._audio

    def set_audio(self, state: AudioState) -> None:
        """The window read the sound server (again): the lists of suggestions are made from it."""
        self._audio_asked = True
        if state != self._audio:
            self._audio = state
            self.audioChanged.emit()

    # -- helpers for QML ------------------------------------------------------------------------------------------

    @pyqtProperty("QVariantMap", constant=True)
    def words(self) -> dict[str, str]:  # pyright: ignore[reportRedeclaration]
        """The texts the fields show on their own (`WORDS`)."""
        return WORDS

    @pyqtSlot(str, str, result="QString")
    @pyqtSlot(str, str, str, result="QString")
    @pyqtSlot(str, str, str, str, result="QString")
    def help(self, text: str, mode: str, link: str = "", default: str = "") -> str:
        """The help of an option as rich text, in the theme `mode`; QML may leave out `link` and `default`."""
        return help_html(text, mode, link or None, default or None)

    @pyqtSlot("QVariantList", str, result="QVariantMap")
    def choiceLines(self, items: list[Any], mode: str) -> dict[str, Any]:
        """The lines of the list of a typed choice (`{text, meaning}` each), for `TypedChoice`."""
        return choice_lines(items, colors_of(mode), WORDS["nothingToPick"])

    @pyqtSlot("QVariant", result="QString")
    def dataText(self, value: Any) -> str:
        """The data of a service as it is typed, an inline table of TOML."""
        return data_text(value)

    @pyqtSlot(str, result="QVariant")
    def parseData(self, text: str) -> Any:
        """The table typed, None for nothing, the text as it is for what is no inline table."""
        return parse_data(text)

    @pyqtSlot(str, str, result="QString")
    def chooseFile(self, title: str, current: str) -> str:
        """The path of a file picked with a dialog: under the home directory as `~/...`; "" for none."""
        return self.choose_file(title, current)

    @staticmethod
    def _file_dialog(title: str, current: str) -> str:
        start = Path(current or "~").expanduser()
        path, _ = QFileDialog.getOpenFileName(None, title, str(start))
        if not path:
            return ""
        home = str(Path.home())
        # the daemon expands ~, which keeps the configuration usable for another user name
        return "~" + path[len(home) :] if path.startswith(home + "/") else path

    # The lists of tables: the entries of the draft (with the new ones that are still empty), what is written and the
    # open entry; see `tables.draft_result`.

    @pyqtSlot("QVariant", result="QVariantList")
    def chips(self, value: Any) -> list[str]:
        """The items of a list as chips (`schema.chips_of`): a cell of a table or a binding gives its value raw."""
        return chips_of(value)

    @pyqtSlot("QVariantMap", str, str, result="QVariantMap")
    def withFeed(self, table: dict[str, Any], kind: str, line: str) -> dict[str, Any]:
        """A binding's table with its `watch` or `poll` (`binding.with_feed`)."""
        return with_feed(table, kind, line)

    @pyqtSlot("QVariant", result="QString")
    def commandText(self, value: Any) -> str:
        """The line of a command (`commands.command_text`): a cell gives a list or a string as written."""
        return command_text(value)

    @pyqtSlot("QVariantList", "QVariantList", result="QVariantList")
    def mappingSynced(self, draft: list[Any], shown: list[Any]) -> list[Any]:
        """The rows of names and numbers a field shows (see `mapping.synced`): its draft while it writes the file's."""
        return mapping.synced(draft, mapping.written(shown))

    @pyqtSlot("QVariantList", result="QVariant")
    def mappingWritten(self, rows: list[Any]) -> Any:
        """What the rows of names and numbers write into the file, None for nothing."""
        return mapping.written(rows)

    @pyqtSlot("QVariantList", result="QVariantList")
    def mappingDuplicates(self, rows: list[Any]) -> list[bool]:
        return mapping.duplicates(rows)

    @pyqtSlot("QVariantList", int, str, "QVariant", result="QVariantList")
    def mappingPut(self, rows: list[Any], index: int, key: str, value: Any) -> list[Any]:
        return mapping.put(rows, index, key, value)

    @pyqtSlot("QVariantList", float, result="QVariantList")
    def mappingAdd(self, rows: list[Any], number: float) -> list[Any]:
        return mapping.added(rows, number)

    @pyqtSlot("QVariantList", int, result="QVariantList")
    def mappingRemove(self, rows: list[Any], index: int) -> list[Any]:
        return mapping.removed(rows, index)

    @pyqtSlot("QVariantList", "QVariantList", result="QVariantList")
    def tableSynced(self, draft: list[Any], shown: list[Any]) -> list[Any]:
        """The entries a list shows: its draft while it writes what the file has, else what the file has."""
        return tables.synced(draft, shown)

    @pyqtSlot("QVariantList", int, result="QVariantMap")
    def tableAdd(self, entries: list[Any], opened: int) -> dict[str, Any]:
        return tables.draft_add(entries, opened)

    @pyqtSlot("QVariantList", int, int, str, "QVariant", result="QVariantMap")
    def tablePut(self, entries: list[Any], opened: int, index: int, name: str, value: Any) -> dict[str, Any]:
        return tables.draft_put(entries, opened, index, {name: value})

    @pyqtSlot("QVariantList", int, int, "QVariantMap", result="QVariantMap")
    def tablePick(self, entries: list[Any], opened: int, index: int, extra: dict[str, Any]) -> dict[str, Any]:
        """An entry after a pick that brought more (a device of another profile of its card brings the card)."""
        brought = tables.card_of(extra)
        return {**tables.draft_put(entries, opened, index, brought), "brought": bool(brought)}

    @pyqtSlot("QVariantList", int, int, result="QVariantMap")
    def tableRemove(self, entries: list[Any], opened: int, index: int) -> dict[str, Any]:
        return tables.draft_remove(entries, opened, index)

    @pyqtSlot("QVariantList", int, int, int, result="QVariantMap")
    def tableMove(self, entries: list[Any], opened: int, index: int, delta: int) -> dict[str, Any]:
        return tables.draft_move(entries, opened, index, delta)

    @pyqtSlot("QVariantList", int, int, int, result="QVariantMap")
    def tableDrop(self, entries: list[Any], opened: int, index: int, before: int) -> dict[str, Any]:
        return tables.draft_drop(entries, opened, index, before)

    @pyqtSlot("QVariantMap", result="QString")
    def programText(self, table: dict[str, Any]) -> str:
        """A table of a part as a list shows it: `launch: mumble`, `service: light.toggle`."""
        return program_text(table)

    @pyqtSlot("QVariantMap", str, "QVariant", str, result="QVariantMap")
    def entityPut(self, table: dict[str, Any], name: str, value: Any, marker: str) -> dict[str, Any]:
        """The table of an entity or a service with an option set (None: removed); the marker stays, even empty."""
        return entity_table.put(table, name, value, marker)

    # -- the entities of Home Assistant ---------------------------------------------------------------------------

    @pyqtSlot()
    def wantEntities(self) -> None:
        """A field of an entity shows: reads the entities if the settings changed or they are old."""
        self.entity_source.want()

    @pyqtSlot()
    def showSettingsOfHomeAssistant(self) -> None:
        self.entity_source.settings_wanted.emit()

    @pyqtSlot(result="QString")
    def entityHint(self) -> str:
        """Why the fields of an entity have no suggestions, "" while they have."""
        return self.entity_source.why()


def forms_of(app: App) -> FormContext:
    """The context of the forms of `app`: made the first time."""
    existing = getattr(app, "_form_context", None)
    if isinstance(existing, FormContext):
        return existing
    context = FormContext(app)
    app._form_context = context  # pyright: ignore[reportAttributeAccessIssue]
    return context
