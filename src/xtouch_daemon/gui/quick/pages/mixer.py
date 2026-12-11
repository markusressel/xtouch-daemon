"""
The page Mixer: the applications that play and record, the outputs, the inputs and the sound cards, with their
volumes, Mute, balance, where a stream plays to, the default, the port and the profile, as pavucontrol has them. It
reads and writes the sound server through its own connection (`MixerAudio`), so it works without a daemon. The rows
come from `gui.domain.mixer`; this backend only holds them for QML and sends the changes.
"""

from typing import TYPE_CHECKING, Any

from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.audio.model import DISCONNECTED, AudioState
from xtouch_daemon.gui.domain.mixer import EMPTY, MAX_VOLUME, Change, Control, Tab, mixer_rows, tab_items, write_of
from xtouch_daemon.gui.quick.models import KeyedListModel
from xtouch_daemon.gui.quick.pages.base import PageBackend
from xtouch_daemon.gui.quick.window.mixer_audio import MixerAudio

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.app import App

CONNECTING = "Connecting to the sound server…"
NO_CONNECTION = "The mixer has no connection to the sound server."


class MixerPage(PageBackend):
    """See the module."""

    tabsChanged = pyqtSignal(arguments=[])
    statusChanged = pyqtSignal(arguments=[])

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.audio: AudioState = DISCONNECTED
        self._tab = Tab.PLAYBACK
        self._status = CONNECTING
        self._rows = KeyedListModel(self)
        make = app.deps.mixer_backend
        self.connection: MixerAudio | None = MixerAudio(make) if make is not None else None
        if self.connection is not None:
            self.connection.changed.connect(self._changed)
            self.connection.failed.connect(self._failed)
        else:
            self._status = NO_CONNECTION
        app.pageChanged.connect(self._page_changed)
        self._page_changed()

    def _page_changed(self) -> None:
        # the connection starts when the page shows the first time: the editor alone doesn't need it
        if self.app.page == "mixer" and self.connection is not None:
            self.connection.start()

    def stop(self) -> None:
        if self.connection is not None:
            self.connection.stop()

    # -- what QML shows -------------------------------------------------------------------------------------------

    @pyqtProperty(QObject, constant=True)
    def rows(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The rows of the tab shown (see `mixer_rows`), each as `key` and `row`."""
        return self._rows

    @pyqtProperty("QVariantList", notify=tabsChanged)
    def tabs(self) -> list[dict[str, Any]]:  # pyright: ignore[reportRedeclaration]
        return tab_items(self.audio, self._tab)

    @pyqtProperty(str, notify=tabsChanged)
    def tab(self) -> str:  # pyright: ignore[reportRedeclaration]
        return self._tab.value

    @pyqtProperty(str, notify=statusChanged)
    def status(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What the page says over its rows: connecting, or what went wrong last; "" while all is well."""
        return self._status

    @pyqtProperty(str, notify=tabsChanged)
    def empty(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What the tab says while it has no rows; "" while it has some."""
        return "" if self._rows.count or not self.audio.connected else EMPTY[self._tab]

    @pyqtProperty(int, constant=True)
    def maxVolume(self) -> int:  # pyright: ignore[reportRedeclaration]
        return MAX_VOLUME

    # -- what QML does --------------------------------------------------------------------------------------------

    @pyqtSlot(str)
    def showTab(self, tab: str) -> None:
        self._tab = Tab(tab)
        self._show()

    @pyqtSlot(str, int)
    def setVolume(self, key: str, percent: int) -> None:
        self._change(Change(key, Control.VOLUME, max(0, min(MAX_VOLUME, percent))))

    @pyqtSlot(str)
    def toggleMute(self, key: str) -> None:
        row = self._row(key)
        if row is not None:
            self._change(Change(key, Control.MUTE, not row["muted"]))

    @pyqtSlot(str, float)
    def setBalance(self, key: str, balance: float) -> None:
        self._change(Change(key, Control.BALANCE, max(-1.0, min(1.0, balance))))

    @pyqtSlot(str)
    def makeDefault(self, key: str) -> None:
        self._change(Change(key, Control.DEFAULT))

    @pyqtSlot(str, str, str)
    def pick(self, key: str, control: str, value: str) -> None:
        """A combo box of a row: `target`, `port` or `profile`."""
        self._change(Change(key, Control(control), value))

    # -- inside ---------------------------------------------------------------------------------------------------

    def _row(self, key: str) -> dict[str, Any] | None:
        return next((dict(values) for k, values in self._rows.rows if k == key), None)

    def _change(self, change: Change) -> None:
        write = write_of(change, self.audio)
        if write is not None and self.connection is not None:
            self.connection.submit(change.slot, write)

    def _changed(self, state: AudioState) -> None:
        self.audio = state
        if state.connected and self._status:
            self._status = ""
            self.statusChanged.emit()
        self._show()

    def _failed(self, message: str) -> None:
        self._status = message
        self.statusChanged.emit()

    def _show(self) -> None:
        self._rows.show(mixer_rows(self.audio, self._tab))
        self.tabsChanged.emit()
