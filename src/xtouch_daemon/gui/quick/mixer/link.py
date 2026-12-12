"""
The mixer's link to the running daemon: its live view (`LiveView`) for the channels, their choices and even loudness,
and what the strips of the control surface show (`changed`, a `DaemonView`, None without a daemon); and the requests
that change a channel through the daemon (`act`), as a button of its strip does. Without a daemon the mixer works
all the same; the link tries again every few seconds, so a daemon that starts later shows up.
"""

from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from xtouch_daemon.gui.domain.mixer import DaemonView, daemon_view
from xtouch_daemon.gui.quick.live_view import LiveView
from xtouch_daemon.live.messages import Act, Reply, Snapshot

RETRY_MS = 3000
"""How often the link looks for a daemon while it has none."""
NO_DAEMON = "The daemon doesn't run: start it to switch its channels"
OLD_DAEMON = "The daemon is older than the mixer: restart it to change its channels here"
MIXES = frozenset({"volume", "mute", "loudness", "loudness_profile"})
"""The actions a daemon takes only with the feature `mix`."""


class DaemonLink(QObject):
    """See the module."""

    changed = pyqtSignal(object, arguments=["view"])
    failed = pyqtSignal(str, arguments=["message"])

    def __init__(self, path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)  # pyright: ignore[reportArgumentType]
        self.view: DaemonView | None = None
        self.live = LiveView(path, self)
        self.live.changed.connect(self._changed)
        self.live.replied.connect(self._replied)
        self.live.known_changed.connect(lambda _: self._changed(self.live.snapshot))
        self.timer = QTimer(self)
        self.timer.setInterval(RETRY_MS)
        self.timer.timeout.connect(self._retry)

    def start(self) -> None:
        self.live.connect_to_daemon()
        self.timer.start()

    def stop(self) -> None:
        self.timer.stop()
        self.live.disconnect_from_daemon()

    def act(self, request: Act) -> None:
        """Asks the daemon to change a channel; says why not (`failed`) when it can't."""
        if self.view is None:
            self.failed.emit(NO_DAEMON)
        elif not self.view.acts or (request.action in MIXES and not self.view.mixes):
            self.failed.emit(OLD_DAEMON)
        elif not self.live.send(request):
            self.failed.emit(NO_DAEMON)

    def _retry(self) -> None:
        if self.live.snapshot is None:
            self.live.connect_to_daemon()

    def _changed(self, snapshot: Snapshot | None) -> None:
        view = daemon_view(snapshot)
        if view is not None:
            # the devices it remembers: the volume a choice that isn't there had last
            view = replace(view, known=self.live.known)
        if view != self.view:
            self.view = view
            self.changed.emit(view)

    def _replied(self, reply: Reply) -> None:
        if reply.kind == "act" and not reply.ok:
            self.failed.emit(reply.message)
