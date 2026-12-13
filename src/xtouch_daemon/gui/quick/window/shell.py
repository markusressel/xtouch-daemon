"""
The window around the pages: what the menus, the footer, the dialogs, the panels and the log of `XTouch.Window` show
and do. `Shell` is `app.shell` in QML.

It decides what the footer says, when Save and apply is enabled, what closing asks, and what happens to the file,
the service, the daemon and the preview.
The parts around it use these (what it shows in the footer and the popovers is in `window/footer.py` and
`window/popovers.py`, the size of the window in `window/geometry.py`):

- `live` (the `LiveView`, `changed` with each snapshot of the daemon), `live_preview`, `daemon` (the `Instance` found,
  or None), `hosting` (the virtual device in the window and the daemon of "Try without a device", see
  `window/hosting.py`), `sound` (the sound server as the forms see it, see `window/sound.py`; `audioChanged`) and
  `document`, `history`, `validation`. The shell is the one owner of all of these: the drawing of the device
  (`DevicePanel`) only reads them.
- `tell(text)` says something in the status line, `refresh_preview()` shows the state of the device, the preview and
  the file anew (call it after hosting a virtual device, a test, ...), `previewChanged` follows it.
- The buttons of the drawing of the device call `hosting` (`try_without_device()`, `restart_daemon()`,
  `use_virtual_device()`, `switch_to_device()`, `open_virtual_device()`, `close_virtual_device()`); the shell saves the
  file for them, and `virtualDeviceOpened` tells the drawing to play on the virtual device.
- `show_slot(n)`, `go_to(problem)`, `showPage(name)` (also for a section of the settings) go to places.
- Each snapshot of the daemon (`refresh_preview`) reaches the drawing (`previewChanged`), the page Slots
  (`show_live`, `show_place`), the page Settings (`show_live`) and the forms (`forms_of(app)`): see `_wire_pages`.
"""

import logging
import sys
from dataclasses import asdict
from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import (
    PYQT_VERSION_STR,
    QFileSystemWatcher,
    QObject,
    QTimer,
    QUrl,
    pyqtProperty,
    pyqtSignal,
    pyqtSlot,
    qVersion,
)  # pyright: ignore[reportUnknownVariableType]
from PyQt6.QtGui import QColor, QDesktopServices, QGuiApplication
from PyQt6.QtQuick import QQuickWindow

from xtouch_daemon.audio.model import DISCONNECTED
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.files import Problem
from xtouch_daemon.gui.domain import docs
from xtouch_daemon.gui.domain.about import about
from xtouch_daemon.gui.domain.apply import apply, describe
from xtouch_daemon.gui.domain.changes import EVERYTHING, Change, Scope
from xtouch_daemon.gui.domain.code_check import Codes, gui_outdated
from xtouch_daemon.gui.domain.connections import connections
from xtouch_daemon.gui.domain.history import History
from xtouch_daemon.gui.domain.live_preview import Place, previewed, unavailable
from xtouch_daemon.gui.domain.problems import place_of
from xtouch_daemon.gui.domain.slots import slots_status
from xtouch_daemon.gui.domain.slots_document import OptionPath, SlotsDocument, Validation
from xtouch_daemon.gui.domain.status import (
    ChangesFacts,
    DeviceOffer,
    Reason,
    Status,
    changes_status,
    device_offer,
    drawing_status,
    offers_virtual_device,
    preview_status,
    runs_older,
)
from xtouch_daemon.gui.domain.tokens import THEMES, ThemeMode
from xtouch_daemon.gui.domain.twin import unavailable as twin_unavailable
from xtouch_daemon.gui.quick import errors
from xtouch_daemon.gui.quick.details import Content, Details
from xtouch_daemon.gui.quick.file_watch import FileWatch
from xtouch_daemon.gui.quick.icons import APP_ICON
from xtouch_daemon.gui.quick.live_preview import LivePreview
from xtouch_daemon.gui.quick.live_view import LiveView
from xtouch_daemon.gui.quick.settings import (
    load_rail_labels,
    load_zoom,
    save_rail_labels,
    save_zoom,
    zoom_step,
)
from xtouch_daemon.gui.quick.theme import Theme, colors_of
from xtouch_daemon.gui.quick.window import messages
from xtouch_daemon.gui.quick.window.dialogs import (
    OVERWRITE,
    OVERWRITE_RELOAD_CANCEL,
    RELOAD,
    SAVE,
    SAVE_DISCARD_CANCEL,
    YES,
    YES_NO,
    Asker,
    Dialogs,
)
from xtouch_daemon.gui.quick.window.footer import audio_pill, footer_bar, place_buttons
from xtouch_daemon.gui.quick.window.geometry import WindowGeometry
from xtouch_daemon.gui.quick.window.hosting import Hosting, start_trial
from xtouch_daemon.gui.quick.window.hover import HoverTips
from xtouch_daemon.gui.quick.window.keys import UndoKeys
from xtouch_daemon.gui.quick.window.log import LogBackend
from xtouch_daemon.gui.quick.window.menus import flat, menus
from xtouch_daemon.gui.quick.window.panels import Panels
from xtouch_daemon.gui.quick.window.popovers import changes_content, keys_content
from xtouch_daemon.gui.quick.window.rich import help_html
from xtouch_daemon.gui.quick.window.service import ServiceBackend
from xtouch_daemon.gui.quick.window.session import Session, from_screen, to_screen
from xtouch_daemon.gui.quick.window.sound import READING, SoundServer
from xtouch_daemon.gui.splash import step
from xtouch_daemon.live.messages import Request, Snapshot
from xtouch_daemon.system import instance, launch
from xtouch_daemon.system.code import installed_code, is_checkout, running_code
from xtouch_daemon.system.instance import Instance
from xtouch_daemon.system.systemd import ServiceError

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.app import App

log = logging.getLogger(__name__)

SERVICE_POLL_MS = 3000
APPLY_GRACE_MS = 2000
"""How long a reload may take before the window says that the daemon did not take the file."""
MIXER = [sys.executable, "-m", "xtouch_daemon", "mixer"]
"""What *View > Mixer* starts: the mixer of the same installation, in a window of its own."""
RAIL = (("slots", "Slots"), ("channels", "Channels"), ("states", "States"), ("settings", "Settings"))
"""The pages of the rail by name and title (`app.PAGES`), for Ctrl+1 to Ctrl+4."""
SETTINGS = ("behavior", "device", "aliases", "mqtt", "homeassistant", "switching", "voip")
"""The sections of the settings: `showPage` takes these names too and shows the page Settings at the section."""


class Shell(QObject):
    """See the module."""

    titleChanged = pyqtSignal(arguments=[])
    statusChanged = pyqtSignal(arguments=[])
    hoverChanged = pyqtSignal(arguments=[])
    disabledChanged = pyqtSignal(arguments=[])
    checkedChanged = pyqtSignal(arguments=[])
    problemsChanged = pyqtSignal(arguments=[])
    barChanged = pyqtSignal(arguments=[])
    editableChanged = pyqtSignal(arguments=[])
    railLabelsChanged = pyqtSignal(arguments=[])
    diskChanged = pyqtSignal(arguments=[])
    outdatedChanged = pyqtSignal(arguments=[])
    previewChanged = pyqtSignal(arguments=[])
    """The state of the device, the preview or the file was shown anew (`refresh_preview`): the drawing follows."""
    audioChanged = pyqtSignal(arguments=[])
    """The sound server was read (see `audio`)."""
    hostedChanged = pyqtSignal(arguments=[])
    """The window hosts a virtual device now, or no longer, or it was plugged in or out or connected."""
    virtualDeviceOpened = pyqtSignal(arguments=[])
    """The window began to host the virtual device (a daemon waits for it): the drawing plays on it."""
    keysRequested = pyqtSignal(arguments=[])
    """The menu Help asked for the keys: QML opens their popover."""
    aboutRequested = pyqtSignal(arguments=[])
    """*Help > About*: QML opens its dialog, centered on the window."""
    closeRequested = pyqtSignal(arguments=[])
    """The menu Quit: QML closes the window (which asks about unsaved changes)."""
    windowAttached = pyqtSignal(arguments=[])

    def __init__(self, app: App) -> None:  # noqa: PLR0915  # sets up all parts of the window
        super().__init__(app)  # pyright: ignore[reportArgumentType]  (PyQt6 types the parent as Self)
        self.app = app
        deps = app.deps
        self.editor = app.editor
        self.service = deps.service
        self.find_daemon = deps.find_daemon
        self.daemon: Instance | None = None
        self.zoom = load_zoom()
        self.rezoom: float | None = None
        """The zoom the next window gets: set when this one closes for a new zoom (see `Session`)."""
        self.last_session: Session | None = None
        """What the next window needs, taken as this one closes for a new zoom."""
        self.window: QQuickWindow | None = None
        self.theme: Theme | None = None
        self._dialogs = Dialogs(self)
        """The dialog QML shows; `asker` is what asks (this one, or a fake of the tests)."""
        self.asker: Asker = deps.dialogs if deps.dialogs is not None else self._dialogs
        self._status = ""
        self._hover = ""
        self._disk = ""
        self._labels = load_rail_labels()
        self._title = "X-Touch Extender"
        self._problems: list[Problem] = []
        self._disabled: list[str] = []
        self._bar = footer_bar(audio=audio_pill(READING))
        self._editable: list[str] = []
        self.geometry = WindowGeometry()
        self._started = False
        self.applying = QTimer(self)
        """Runs for a moment after a reload, while the daemon takes the file."""
        self.applying.setSingleShot(True)
        self.applying.setInterval(APPLY_GRACE_MS)
        self.applying.timeout.connect(self.refresh_preview)
        self.hosting = Hosting(
            self,
            deps.virtual_socket or instance.virtual_device_socket_file(),
            deps.extra.get("launch_trial", start_trial),  # pyright: ignore[reportArgumentType]
        )
        """The virtual device and the daemon of "Try without a device"."""
        if deps.session is not None and deps.session.trying is not None:
            self.hosting.keep_trying(deps.session.trying)
        self.resume_place = Place(deps.session.preview) if deps.session is not None else None
        """Where the preview showed in the window before the zoom: it goes there once it can."""

        self.live = LiveView(deps.live_socket or instance.socket_file(), self)
        self.live.changed.connect(lambda _: self.refresh_preview())
        self.live_preview = LivePreview(self.live, self.document)
        self.live_preview.changed.connect(self.refresh_preview)
        self._panels = Panels(self)
        self._log = LogBackend(self.live, self.colors, self)
        self._panels.log_panel.changed.connect(lambda: self._log.setActive(self._panels.log_panel.shown))
        codes = deps.extra.get("codes")
        self.codes = codes if isinstance(codes, Codes) else Codes(running_code(), installed_code, is_checkout())
        """The code the window runs and the one installed (see `domain.code_check`)."""
        self._outdated = ""
        self._controls = ServiceBackend(self.service, self.asker, self.rich, self.codes, self)
        self._controls.changed.connect(self.refresh_service)
        self._controls.told.connect(self.tell)
        self._controls.settingsAsked.connect(self.showPage)
        self.sound = SoundServer(self, deps.session.audio if deps.session is not None else DISCONNECTED)
        self.changes_details = Details(self._changes_content, self.rich, self)
        self.keys_details = Details(lambda: keys_content(self.menu_data), self.rich, self)
        self.changes: Status | None = None
        self.menu_data = menus([(name, title) for name, title in RAIL])
        self.entries = {item["id"]: item for item in flat(self.menu_data)}
        self.undo_keys = UndoKeys(self)  # pyright: ignore[reportArgumentType]
        self.hover: HoverTips | None = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_service)
        # a daemon that starts: its live view at once, not at the next poll, so the drawing shows its startup sequence
        self.runtime_watch = QFileSystemWatcher([str(self.live.path.parent)], self)
        self.runtime_watch.directoryChanged.connect(self._runtime_changed)
        self._live_socket_there = self.live.path.exists()
        self.file_watch = FileWatch(self.document.path, self)
        """Changes of the file on disk by someone else (see `_file_changed`)."""
        self.file_watch.changed.connect(self._file_changed)
        self.editor.changed.connect(self._document_changed)
        errors.listen(self._error_raised)
        app.pageChanged.connect(self._page_changed)

    # -- the parts ------------------------------------------------------------------------------------------------

    @property
    def document(self) -> SlotsDocument:
        return self.editor.document

    @property
    def history(self) -> History[SlotsDocument]:
        return self.editor.history

    @property
    def validation(self) -> Validation:
        return self.editor.validation

    def colors(self) -> dict[str, QColor]:
        """The colors of the theme QML shows."""
        if self.theme is not None:
            return self.theme.colors
        return colors_of(THEMES[ThemeMode.DARK])

    def rich(self, text: str) -> str:
        """`text` (a help with `code` and the words of the configuration) as markup in the colors of the theme."""
        return help_html(text, self.colors())

    @pyqtSlot(QObject, QObject)
    def attach(self, window: QObject, theme: QObject) -> None:
        """QML, when the window is made: starts what needs it (the service, the sound server, the file)."""
        assert isinstance(window, QQuickWindow)
        assert isinstance(theme, Theme)
        self.window, self.theme = window, theme
        theme.modeChanged.connect(self._theme_changed)
        self.checkedChanged.emit()
        self.hover = HoverTips(window, self._hovered)
        app = QGuiApplication.instance()
        assert app is not None
        app.installEventFilter(self.undo_keys)
        for changed in (window.widthChanged, window.heightChanged, window.xChanged, window.yChanged):
            changed.connect(lambda: self.geometry.remember(self.window))
        session = self.app.deps.session
        if session is not None:
            window.setGeometry(from_screen(session.geometry, window.devicePixelRatio()))
            if session.maximized:
                window.showMaximized()
        else:
            self.geometry.restore_size(window)
        self.start()
        self.windowAttached.emit()

    def start(self) -> None:
        """Reads the sound server, finds the daemon and shows everything; once."""
        if self._started:
            return
        self._started = True
        self.timer.start(SERVICE_POLL_MS)
        with step("Connecting the pages"):
            self._wire_pages()
        with step("Reading the sound server"):
            self.sound.start()
        self.refresh_service()
        with step("Checking the configuration"):
            self._document_changed(EVERYTHING)
        with step("Opening the page"):
            self._page_changed()
        self._panels.log_panel.changed.emit()

    # -- properties for QML ---------------------------------------------------------------------------------------

    @pyqtProperty(str, notify=titleChanged)
    def title(self) -> str:  # pyright: ignore[reportRedeclaration]
        """The title of the window: the file, with • while it has unsaved changes."""
        return self._title

    @pyqtProperty(str, notify=statusChanged)
    def statusText(self) -> str:  # pyright: ignore[reportRedeclaration]
        return self._status

    @pyqtProperty(str, notify=hoverChanged)
    def hoverTip(self) -> str:  # pyright: ignore[reportRedeclaration]
        """The first paragraph of the tip of what the mouse is over: it replaces the status line meanwhile."""
        return self._hover

    @pyqtProperty("QVariantMap", notify=disabledChanged)
    def enabledMap(self) -> dict[str, bool]:  # pyright: ignore[reportRedeclaration]
        """Whether each menu entry (and footer button: `save`, `revert`, `undo`, `redo`) does something now, by id."""
        return {id: id not in self._disabled for id in self.entries}

    @pyqtProperty("QVariantMap", notify=checkedChanged)
    def checkedMap(self) -> dict[str, bool]:  # pyright: ignore[reportRedeclaration]
        """Whether each menu entry is on (a checkable one: a panel shown, the theme, the zoom), by id."""
        checked = self._checked()
        return {id: id in checked for id in self.entries}

    @pyqtProperty("QStringList", notify=problemsChanged)
    def problems(self) -> list[str]:  # pyright: ignore[reportRedeclaration]
        """What the list of problems says of each, in order."""
        return [self._problem_text(problem) for problem in self._problems]

    @pyqtProperty(str, notify=problemsChanged)
    def problemsText(self) -> str:  # pyright: ignore[reportRedeclaration]
        count = len(self._problems)
        return f"{count} problem{'' if count == 1 else 's'}"

    @pyqtProperty("QVariantMap", notify=barChanged)
    def bar(self) -> dict[str, Any]:  # pyright: ignore[reportRedeclaration]
        """What the footer shows besides the status line: `audio`, `changes`, `places`, `message`, `restart`, ..."""
        return self._bar

    @pyqtProperty("QStringList", notify=editableChanged)
    def editable(self) -> list[str]:  # pyright: ignore[reportRedeclaration]
        """What the Edit menu can do to the list of the page shown now (see `PageBackend.editable`)."""
        return self._editable

    @pyqtProperty("QVariantList", constant=True)
    def menus(self) -> list[dict[str, Any]]:  # pyright: ignore[reportRedeclaration]
        return self.menu_data

    @pyqtProperty("QVariantList", constant=True)
    def shortcuts(self) -> list[dict[str, Any]]:  # pyright: ignore[reportRedeclaration]
        """Every key of the menus: `id` and one `sequence` (an entry with two keys is two items)."""
        return [{"id": item["id"], "sequence": key} for item in self.entries.values() for key in item["keys"]]

    @pyqtProperty(bool, notify=railLabelsChanged)
    def railLabels(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """Whether the rail shows the names of the pages under their icons."""
        return self._labels

    @pyqtProperty(str, notify=outdatedChanged)
    def outdatedMessage(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What the bar over the page says while the window runs older code than is installed; "" hides the bar."""
        return self._outdated

    @pyqtProperty(str, notify=diskChanged)
    def diskMessage(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What the bar over the page says while the file changed on disk or can't be read; "" hides the bar."""
        return self._disk

    @pyqtProperty(str, constant=True)
    def logo(self) -> str:  # pyright: ignore[reportRedeclaration]
        """The icon of the project, for the menu bar."""
        return QUrl.fromLocalFile(str(APP_ICON)).toString()

    @pyqtProperty("QVariantMap", constant=True)
    def about(self) -> dict[str, str]:  # pyright: ignore[reportRedeclaration]
        """*Help > About*: `name`, `version`, `description`, `license`, `homepage`, `issues` and `runtime`."""
        return asdict(about({"Qt": qVersion() or "", "PyQt": PYQT_VERSION_STR}))

    @pyqtProperty(QObject, constant=True)
    def panels(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """Where the Device and the Log are (see `Panels`)."""
        return self._panels

    @pyqtProperty(QObject, constant=True)
    def logView(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self._log

    @pyqtProperty(QObject, constant=True)
    def dialogs(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self._dialogs

    @pyqtProperty(QObject, constant=True)
    def serviceControls(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self._controls

    @pyqtProperty(QObject, constant=True)
    def audioPopover(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self.sound.details

    @pyqtProperty(QObject, constant=True)
    def changesPopover(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self.changes_details

    @pyqtProperty(QObject, constant=True)
    def keysPopover(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self.keys_details

    def place_text(self) -> str:
        """Where the page Slots says the preview shows: "On the device", "In the GUI" or "Nowhere: why"."""
        reason = twin_unavailable(self.live.snapshot, self.live.owned)
        if self.live_preview.on:
            return "On the device"
        return "In the GUI" if reason is None else f"Nowhere: {reason.short}"

    # -- the status line ------------------------------------------------------------------------------------------

    @pyqtSlot(str)
    def tell(self, text: str) -> None:
        """Says `text` in the status line."""
        if text != self._status:
            self._status = text
            self.statusChanged.emit()

    def _hovered(self, tip: str) -> None:
        if tip != self._hover:
            self._hover = tip
            self.hoverChanged.emit()

    def _error_raised(self, text: str) -> None:
        """An error no code caught (see `errors`): the window goes on, the status line says it."""
        self.tell(messages.error_raised(text))

    # -- menus and shortcuts --------------------------------------------------------------------------------------

    def _checked(self) -> list[str]:
        checked = [f"zoom.{self.zoom:g}"]
        if self.theme is not None:
            checked.append(f"theme.{self.theme.mode}")
        for panel in (self._panels.device_panel, self._panels.log_panel):
            if panel.shown:
                checked.append(panel.name)
            checked.append(f"{panel.name}.place.{panel.place}")
        if self._labels:
            checked.append("labels")
        return checked

    def _theme_changed(self) -> None:
        self.checkedChanged.emit()
        self._log.redraw()

    def _set_disabled(self) -> None:
        enabled = {
            "save": self._savable(),
            "revert": self.document.modified or self.document.overruled is not None,
            "undo": self.history.can_undo,
            "redo": self.history.can_redo,
        }
        edit = {
            action: action in self._editable for action in ("cut", "copy", "paste", "duplicate", "remove", "rename")
        }
        disabled = [name for name, on in {**enabled, **edit}.items() if not on]
        if disabled != self._disabled:
            self._disabled = disabled
            self.disabledChanged.emit()

    @pyqtSlot(str)
    def trigger(self, id: str) -> None:  # noqa: C901  # a dispatch: one case per action
        """Does the entry `id` of a menu (also the keys of the window)."""
        if id in self._disabled:
            return
        panels = {"device": self._panels.device_panel, "log": self._panels.log_panel}
        match id.split("."):
            case ["save"]:
                self.save()
            case ["revert"]:
                self.revert()
            case ["quit"]:
                self.closeRequested.emit()
            case ["undo"]:
                self.undo()
            case ["redo"]:
                self.redo()
            case ["cut" | "copy" | "paste" | "duplicate" | "remove" | "rename" as action]:
                self.edit(action)
            case ["page", name]:
                self.app.showPage(name)
            case ["device" | "log" as name]:
                panels[name].toggle()
                self.checkedChanged.emit()
            case ["device" | "log" as name, "place", place]:
                panels[name].setPlace(place)
                panels[name].setShown(True)
                self.checkedChanged.emit()
            case ["labels"]:
                self.setRailLabels(not self._labels)
            case ["theme", mode]:
                assert self.theme is not None
                self.theme.setMode(mode)
            case ["zoom", "in"]:
                self.zoom_to(zoom_step(self.zoom, 1))
            case ["zoom", "out"]:
                self.zoom_to(zoom_step(self.zoom, -1))
            case ["zoom", "reset"]:
                self.zoom_to(1.0)
            case ["zoom", *level]:
                self.zoom_to(float(".".join(level)))
            case ["docs"]:
                QDesktopServices.openUrl(QUrl(docs.DOCS_URL))
            case ["keys"]:
                self.keysRequested.emit()
            case ["about"]:
                self.aboutRequested.emit()
            case ["mixer"]:
                launch.spawn_detached(MIXER)

    @pyqtSlot(bool)
    def setRailLabels(self, shown: bool) -> None:
        if shown != self._labels:
            self._labels = shown
            save_rail_labels(shown)
            self.railLabelsChanged.emit()
            self.checkedChanged.emit()

    # -- pages ----------------------------------------------------------------------------------------------------

    def _page_backend(self, name: str) -> QObject | None:
        return {
            "slots": self.app.slots,
            "channels": self.app.channels,
            "states": self.app.states,
            "settings": self.app.settings,
        }.get(name)

    def _page_changed(self) -> None:
        """The page shown changed: the Edit menu works on its list."""
        page = self._page_backend(self.app.page)
        editable: list[str] = list(page.property("editable") or []) if page is not None else []
        if editable != self._editable:
            self._editable = editable
            self.editableChanged.emit()
            self._set_disabled()

    @pyqtSlot(str)
    def showPage(self, name: str) -> None:
        """Shows a page of the rail, or a section of the settings (the page Settings at that section)."""
        if name in SETTINGS:
            self.app.showPage("settings")
            show = getattr(self.app.settings, "showSection", None)
            if show is not None:
                show(name)
            return
        self.app.showPage(name)

    def show_slot(self, slot: int) -> None:
        """The slot (1 for the leftmost one) on the page Slots."""
        self.app.slots.selectSlot(slot)  # pyright: ignore[reportAttributeAccessIssue]
        self.app.showPage("slots")

    def go_to(self, problem: Problem) -> None:
        """Shows the page of the problem (see `place_of`), at the option the problem is about."""
        place = place_of(problem)
        if place is None:
            return
        if place.slot is not None:
            self.show_slot(place.slot)
            return
        self._reveal(place.page, problem.path)

    def reveal_option(self, path: OptionPath) -> None:
        """Shows the option at `path` of a section of the settings, e.g. `("device", "touchless_faders")`."""
        self._reveal(str(path[0]), path)

    def _reveal(self, page_name: str, path: OptionPath) -> None:
        self.showPage(page_name)
        page = self._page_backend("settings" if page_name in SETTINGS else page_name)
        if page is not None:
            page.reveal(list(path))  # pyright: ignore[reportAttributeAccessIssue]

    def use_without_touch(self, faders: tuple[int, ...]) -> None:
        """
        Faders that move without a touch (from 1) become `touchless_faders` of the file, which is saved and applied:
        a move of them counts as a touch.
        """
        if self.daemon is None or self.document.path.resolve() != self.daemon.config:
            self.tell("The daemon reads another file: add the faders to Touchless faders on its page Extender.")
            return
        if self.document.modified:
            question = "This saves the file: your other changes too. Save them and use the faders without touch?"
            if self.asker.ask("Use without touch", question, YES_NO) != YES:
                return
        path = ("device", "touchless_faders")
        touchless = {int(fader) for fader in self.document.get(path, [])}
        self.document.set(path, sorted(touchless | set(faders)))
        self.editor.edited(Change(Scope.VALUE, path))
        self.save()

    @pyqtSlot(int)
    def pickProblem(self, index: int) -> None:
        """An entry of the list of problems: an unknown option is removed, any other is shown."""
        problem = self._problems[index]
        if problem.kind == "extra_forbidden":
            self.editor.unset(problem.path)
        else:
            self.go_to(problem)

    @staticmethod
    def _problem_text(problem: Problem) -> str:
        if problem.kind == "extra_forbidden":
            return f"{problem.location}: unknown option, click to remove it"
        return str(problem) if problem.path else problem.message

    @pyqtSlot(str)
    def edit(self, action: str) -> None:
        """Does an action of the Edit menu to the entry picked in the list of the page shown."""
        page = self._page_backend(self.app.page)
        if page is not None and action in self._editable:
            page.edit(action)  # pyright: ignore[reportAttributeAccessIssue]

    # -- the document ---------------------------------------------------------------------------------------------

    def _document_changed(self, change: Change) -> None:
        """The document changed (see `Change`): the title, the problems and what can be done show anew."""
        if change.scope is not Scope.FILE:
            # what the window said was about the document before
            self._bar_restart = False
            self.tell("")
        self._problems = list(self.validation.problems)
        self.problemsChanged.emit()
        mark = "• " if self.document.modified else ""
        new = " (new)" if not self.document.exists else ""
        title = f"{mark}{self.document.path.name}{new}"
        if title != self._title:
            self._title = title
            self.titleChanged.emit()
        for page in (self.app.slots, self.app.channels, self.app.states, self.app.settings):
            show = getattr(page, "show_document", None)
            if show is not None:
                show(change)
        self.live_preview.document_changed()
        self.refresh_preview()

    _bar_restart = False

    @pyqtSlot()
    def undo(self) -> None:
        if self.editor.undo():
            self.tell(messages.UNDONE)

    @pyqtSlot()
    def redo(self) -> None:
        if self.editor.redo():
            self.tell(messages.REDONE)

    def move_slot(self, source: int, target: int) -> None:
        """A strip was dragged to another place: its slot moves there, and stays picked."""
        self.editor.move_slot(source, target)
        self.tell(messages.slot_moved(source, target))
        self.app.slots.selectSlot(target)  # pyright: ignore[reportAttributeAccessIssue]

    # -- the preview and the footer -------------------------------------------------------------------------------

    def _savable(self) -> bool:
        """
        "Save and apply" while there is something to save, or the daemon runs another version of the file (e.g. one
        changed outside the GUI): then it only reloads the daemon.
        """
        saved = self.document.saved_config if self.document.exists else None
        stale = not self.applying.isActive() and runs_older(self.daemon, self.live.snapshot, self.document.path, saved)
        return self.validation.config is not None and (self.document.modified or not self.document.exists or stale)

    def _device_simulates(self, snapshot: Snapshot | None) -> bool:
        """Whether the device shows the situation of Simulate of this window."""
        preview = self.live_preview
        return preview.on and preview.simulating and snapshot is not None and snapshot.simulated

    def previewing(self) -> bool:
        """Whether the drawing shows a preview of this window: on its twin, or on the device."""
        preview = self.live_preview
        snapshot = self.live.snapshot
        on_device = previewed(snapshot, self.validation.config, preview.running) or self._device_simulates(snapshot)
        return preview.in_gui or (preview.on and on_device)

    @pyqtSlot(str)
    def setPlace(self, place: str) -> None:
        """The control Preview: where the changes show (`gui`, `device`, `off`)."""
        self.live_preview.set_place(Place(place))

    def situation_changed(self) -> None:
        """Simulate started, changed or ended on the page Slots: the preview follows, where it shows."""
        self.live_preview.set_situation(getattr(self.app.slots, "what_if", None))

    def refresh_preview(self) -> None:
        """Shows the device (live while the daemon tells what it shows), whether it runs the file, and the footer."""
        snapshot = self.live.snapshot
        if self.hosting.trying is not None and offers_virtual_device(snapshot, self.hosting.hosted is not None):
            # the daemon started to try without a device waits for its device: here it is
            self.hosting.open_virtual_device()
        device_reason = unavailable(self.daemon, snapshot, self.document.path, self.live.owned)
        gui_reason = twin_unavailable(snapshot, self.live.owned)
        self._keep_place_possible(device_reason)
        self.changes = self._changes_status(snapshot)
        saved = self.document.saved_config
        device = saved.device.name if saved is not None else "the device"
        self._controls.show_state(self.daemon, snapshot)
        self._show_outdated(snapshot)
        self._controls.show_connections(connections(snapshot, device))
        self._show_footer(
            self.changes, place_buttons({Place.GUI: gui_reason, Place.DEVICE: device_reason}, self.live_preview.place)
        )
        self._set_disabled()
        self.changes_details.refresh_if_open()
        self.previewChanged.emit()
        self._show_pages(snapshot)

    def _keep_place_possible(self, device_reason: Reason | None) -> None:
        """Moves the preview off the device when it can't be there, and back when it can again (`resume_place`)."""
        preview = self.live_preview
        if device_reason is not None and preview.place == Place.DEVICE:
            preview.set_place(Place.GUI)
        elif self.resume_place is not None and (device_reason is None or self.resume_place != Place.DEVICE):
            place, self.resume_place = self.resume_place, None
            preview.set_place(place)

    def _changes_content(self) -> Content:
        return changes_content(self.changes, self.document.path, self.daemon)

    def _changes_status(self, snapshot: Snapshot | None) -> Status:
        """The pill next to Save and apply."""
        preview = self.live_preview
        saved = self.document.saved_config
        shows_document = previewed(snapshot, self.validation.config, preview.running)
        return changes_status(
            ChangesFacts(
                daemon=self.daemon,
                snapshot=snapshot,
                path=self.document.path,
                saved=saved if self.document.exists else None,
                modified=self.document.modified,
                applying=self.applying.isActive(),
                previewed=shows_document and self.document.modified,
                trying=preview.on,
                problems=self.validation.config is None,
                simulated=self._device_simulates(snapshot),
                place=preview.place.value,
                what_if=getattr(self.app.slots, "what_if", None) is not None,
            )
        )

    def _show_footer(self, changes: Status, places: list[dict[str, Any]]) -> None:
        preview = self.live_preview
        message = f"The preview keeps the version before: {preview.error}" if preview.error else preview.notice
        self._show_bar(
            footer_bar(
                self.sound.pill,
                changes,
                preview_shown=preview.wanted or preview.running,
                places=places,
                message=message or "",
                restart=bool(self._bar_restart and self.daemon is not None and self.daemon.systemd),
            )
        )

    def _show_pages(self, snapshot: Snapshot | None) -> None:
        """Gives the pages what the daemon tells now."""
        if not self._started:
            return
        self.app.slots.show_place(self.place_text())  # pyright: ignore[reportAttributeAccessIssue]
        self.app.slots.show_live(snapshot)  # pyright: ignore[reportAttributeAccessIssue]
        self.app.settings.show_live(snapshot)  # pyright: ignore[reportAttributeAccessIssue]
        for page in (self.app.channels, self.app.states):
            show = getattr(page, "show_live", None)
            if show is not None:
                show(snapshot)

    def _twin_changed(self) -> None:
        """The virtual twin of the preview shows something new: the cards show it too, while they show the twin."""
        if self._started:
            self.app.slots.show_live(self.live.snapshot)  # pyright: ignore[reportAttributeAccessIssue]

    def _send(self, request: Request) -> None:
        """What the forms send to the daemon."""
        self.live.send(request)

    def _wire_pages(self) -> None:
        """Tells the pages what they reach outside of themselves: the daemon, the twin, the sound server."""
        from xtouch_daemon.gui.quick.forms.context import forms_of
        from xtouch_daemon.gui.quick.pages.slots import Live
        from xtouch_daemon.gui.quick.pages.states import StatesLive

        context = forms_of(self.app)
        context.snapshot = lambda: self.live.snapshot
        context.known = lambda: self.live.known
        context.send = self._send
        if self.app.deps.session is not None:
            # a new zoom goes on with what the last window read
            context.set_audio(self.sound.audio)
        if not isinstance(self.app.deps.extra.get("slots_live"), Live):
            self.app.slots.live = Live(  # pyright: ignore[reportAttributeAccessIssue]
                snapshot=lambda: self.live.snapshot,
                request=self.live.send,
                twin_slots=lambda: self.live.twin.slots if self.live.twin is not None else None,
                simulate_unavailable=lambda: twin_unavailable(self.live.snapshot, self.live.owned),
                shows_twin=lambda: self.live_preview.in_gui,
                audio=lambda: self.sound.audio,
                # "Edit the channel" of a slot opens that channel (or pool) on the page Channels
                show_channel=lambda name: self.app.channels.show_channel(name),  # pyright: ignore[reportAttributeAccessIssue]
                show_pool=lambda name: self.app.channels.show_pool(name),  # pyright: ignore[reportAttributeAccessIssue]
            )
        if not isinstance(self.app.deps.extra.get("states_live"), StatesLive):
            self.app.states.live = StatesLive(  # pyright: ignore[reportAttributeAccessIssue]
                snapshot=lambda: self.live.snapshot, request=self.live.send
            )
        self.app.slots.simulated.connect(self.situation_changed)  # pyright: ignore[reportAttributeAccessIssue]
        self.live.twin_changed.connect(lambda _view: self._twin_changed())

    def _show_bar(self, bar: dict[str, Any]) -> None:
        if bar != self._bar:
            self._bar = bar
            self.barChanged.emit()

    def drawing_status(self) -> Status:
        """What the drawing of the device says about what it shows (for the pill of the drawing)."""
        snapshot = self.live.snapshot
        preview = self.live_preview
        saved = self.document.saved_config
        device = saved.device.name if saved is not None else "the device"
        hosting = self.hosting.hosted is not None
        shows_document = previewed(snapshot, self.validation.config, preview.running)
        on_device = preview.on and (shows_document or self._device_simulates(snapshot))
        return drawing_status(preview_status(self.daemon, snapshot, device, hosting), preview.in_gui, on_device)

    def slots_status_text(self) -> Any:
        return slots_status(self.live.snapshot)

    def device_offer(self) -> DeviceOffer | None:
        """What the window offers while the device is plugged in and the daemon drives the virtual one."""
        saved = self.document.saved_config
        device = saved.device.name if saved is not None else "the device"
        file_virtual = saved is not None and saved.device.virtual
        return device_offer(self.live.snapshot, device, file_virtual, self.hosting.trying is not None)

    def show_audio_pill(self, pill: dict[str, Any]) -> None:
        """The pill of the sound server is a new one (it reads it again): the footer shows it."""
        self._show_bar({**self._bar, "audio": pill})

    def sound_changed(self) -> None:
        """The sound server was read (`sound`): the forms suggest what it has."""
        if self._started:
            from xtouch_daemon.gui.quick.forms.context import forms_of

            forms_of(self.app).set_audio(self.sound.audio)
        self.audioChanged.emit()

    # -- the service ----------------------------------------------------------------------------------------------

    def _runtime_changed(self, _directory: str) -> None:
        """Something changed in the directory of the live view: the daemon may have started or stopped."""
        there = self.live.path.exists()
        if there != self._live_socket_there:
            self._live_socket_there = there
            self.refresh_service()

    @pyqtSlot()
    def refresh_service(self) -> None:
        """Finds the daemon (and its live view) and the state of the service again."""
        with step("Looking for the daemon"):
            self.daemon = self.find_daemon()
        if self.daemon is None:
            self.live.disconnect_from_daemon()
        else:
            with step("Connecting to the daemon"):
                self.live.connect_to_daemon()
        with step("Showing what the daemon runs"):
            self.refresh_preview()

    @pyqtSlot()
    def restartService(self) -> None:
        """The button Restart the service of the footer (after a save that needs a restart)."""
        self._restart()

    def _restart(self) -> None:
        self._bar_restart = False
        try:
            self.service.restart()
        except ServiceError as e:
            self.asker.tell("Service", str(e))
            self.refresh_preview()
            return
        self.tell(messages.RESTARTING)
        self.refresh_service()

    # -- the file -------------------------------------------------------------------------------------------------

    @pyqtSlot(result=bool)  # pyright: ignore[reportArgumentType]
    def save(self) -> bool:
        """Saves and applies the configuration; False when it could not be saved."""
        if self.validation.config is None:
            self.asker.tell("Not saved", "Fix the problems first: the daemon would not take the file.")
            return False
        if not self._savable():
            # nothing changed
            return True
        restart_sections = self.document.restart_sections
        if self.document.modified or not self.document.exists:
            if self.document.changed_on_disk() and not self._overwrite():
                return False
            try:
                self.document.save()
            except (OSError, ConfigError) as e:
                self.asker.tell("Saving failed", str(e))
                return False
        # else the file is saved: the daemon runs another version of it and is only reloaded
        # the daemon loads the file (also one it is not told to reload: it watches the file during a preview)
        self.live_preview.saved()
        try:
            applied = apply(self.daemon, self.document.path, restart_sections)
        except OSError as e:
            # e.g. it ended a moment ago
            assert self.daemon is not None
            self.tell(f"Saved, but reloading {describe(self.daemon)} failed: {e}")
        else:
            self.tell(applied.message)
            if applied.reloaded:
                self.applying.start()
            # the window restarts only the service
            self._bar_restart = applied.restart_needed
        self.editor.saved()
        self.refresh_service()
        return True

    @pyqtSlot()
    def revert(self) -> None:
        if self.reload():
            self.tell(messages.REVERTED)

    @pyqtSlot(result=bool)  # pyright: ignore[reportArgumentType]
    def reload(self) -> bool:
        """Reads the file again, one step to undo; False (and the bar says why) while it can't be read."""
        try:
            self.editor.revert()
        except ConfigError as e:
            self._show_disk(messages.disk_unreadable(e))
            return False
        self._show_disk("")
        return True

    @pyqtSlot()
    def keepMine(self) -> None:
        """Goes on with the changes here: the next save overwrites the file on disk without asking."""
        self.document.overrule()
        self._show_disk("")
        self.editor.saved()

    def _file_changed(self) -> None:
        """
        Something happened to the file on disk. Another text than the window read: without unsaved changes it reads
        it again, with them the bar asks (Reload or Keep mine). The window's own saves are no change.
        """
        if not self.document.changed_on_disk():
            # e.g. the file is back to what the window read
            self._show_disk("")
            return
        if self.document.modified:
            self._show_disk(messages.DISK_CHANGED)
        elif self.reload():
            self.tell(messages.reloaded(self.document.path.name))

    def _show_outdated(self, snapshot: Snapshot | None) -> None:
        disk = None if self.document.modified or not self.document.exists else self.document.disk
        message = gui_outdated(self.codes, snapshot, disk, self.validation.config is None)
        if message != self._outdated:
            self._outdated = message
            self.outdatedChanged.emit()

    def _show_disk(self, message: str) -> None:
        if message != self._disk:
            self._disk = message
            self.diskChanged.emit()

    def _overwrite(self) -> bool:
        """The file changed on disk since it was read: whether to overwrite it (Reload reads it instead)."""
        answer = self.asker.ask(
            "The file changed on disk",
            "Someone else changed the file since the window read it. Overwrite it with the changes here?",
            OVERWRITE_RELOAD_CANCEL,
        )
        if answer == RELOAD:
            self.reload()
        return answer == OVERWRITE

    # -- zoom -----------------------------------------------------------------------------------------------------

    def zoom_to(self, zoom: float) -> None:
        """Closes the window for a new one at `zoom` (see `Session`), keeping everything that is not saved."""
        if zoom == self.zoom:
            return
        save_zoom(zoom)
        self.rezoom = zoom
        self.closeRequested.emit()

    def session(self) -> Session:
        """What the next window needs to go on where this one is."""
        window = self.window
        assert window is not None
        geometry, maximized = self.geometry.current(window)
        return Session(
            history=self.history,
            page=self.app.page,
            geometry=to_screen(geometry, window.devicePixelRatio()),
            maximized=maximized,
            audio=self.sound.audio,
            preview=self.live_preview.place.value,
            trying=self.hosting.trying,
        )

    # -- closing --------------------------------------------------------------------------------------------------

    @pyqtSlot(result=bool)  # pyright: ignore[reportArgumentType]
    def closeAllowed(self) -> bool:
        """
        QML asks when the window is closed: with unsaved changes (and no new zoom, which takes them along) it asks
        what to do with them; False keeps the window. True ends what the window started.
        """
        if self.document.modified and self.rezoom is None:
            question = "Save the changes before closing?"
            if self.live_preview.running and self.live_preview.on:
                question += (
                    " The device runs them now (Preview: On the device): without saving, it goes back to the file."
                )
            answer = self.asker.ask("Unsaved changes", question, SAVE_DISCARD_CANCEL)
            if answer == "cancel" or (answer == SAVE and not self.save()):
                self.rezoom = None
                return False
        self.shutdown()
        return True

    def shutdown(self) -> None:
        """Ends what the window started: the preview goes back to the file, the trial daemon ends or goes on."""
        if self.rezoom is not None:
            self.last_session = self.session()
        # back to the file (the daemon would notice the closed connection too); after a new zoom the next window
        # previews again (see `Session`)
        self.live_preview.stop()
        self.timer.stop()
        self.sound.stop()
        self.geometry.save_size(self.window)
        if self.hover is not None:
            self.hover.stop()
        app = QGuiApplication.instance()
        if app is not None:
            app.removeEventFilter(self.undo_keys)
        self.hosting.release(hand_over=self.rezoom is not None)
