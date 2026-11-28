"""
The virtual device in the window and the daemon that drives it. `Hosting` is `shell.hosting`.

Without a control surface, "Try without a device" starts a daemon with `--virtual-device` (the trial daemon: it ends
with the window), and the window hosts the virtual device the daemon waits for (`hosted`): the mouse on the drawing is
a hand on it. For a daemon that already runs, `use_virtual_device` turns `[device] virtual` on in the file, and
`switch_to_device` goes back to the plugged-in control surface.
"""

import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PyQt6.QtCore import QProcess

from xtouch_daemon.gui.domain.changes import Change, Scope
from xtouch_daemon.gui.domain.status import Switch
from xtouch_daemon.gui.quick.device.virtual_device import HostedDevice
from xtouch_daemon.gui.quick.window import messages
from xtouch_daemon.gui.quick.window.dialogs import YES, YES_NO
from xtouch_daemon.simulator.server import AlreadyServed

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.window.shell import Shell


def start_trial(path: Path) -> QProcess:
    """A daemon with the virtual device on `path` (see `Hosting.try_without_device`)."""
    process = QProcess()
    process.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedChannels)
    process.start(sys.executable, ["-m", "xtouch_daemon", "run", "--virtual-device", "--config", str(path)])
    return process


class Hosting:
    """See the module."""

    def __init__(self, shell: Shell, virtual_socket: Path, launch_trial: Callable[[Path], QProcess]) -> None:
        self.shell = shell
        self.virtual_socket = virtual_socket
        self.launch_trial = launch_trial
        self.trying: QProcess | None = None
        """The daemon started by "Try without a device"; it ends with the window."""
        self.restarting_trial = False
        self.hosted: HostedDevice | None = None
        """The virtual device while the window hosts it (see `open_virtual_device`)."""

    def try_without_device(self) -> None:
        """
        Starts a daemon with the virtual device on this file (saved first if it is new), and opens the device in the
        window once the daemon waits for it (see `Shell.refresh_preview`).
        """
        shell = self.shell
        if self.trying is not None:
            return
        if not shell.document.exists and not shell.save():
            return
        self.keep_trying(self.launch_trial(shell.document.path))
        shell.tell(messages.TRIAL_STARTING)

    def keep_trying(self, process: QProcess) -> None:
        """The daemon to try without a device is this window's: it ends with it."""
        process.setParent(self.shell)  # pyright: ignore[reportArgumentType]  (PyQt6 types the parent as Self)
        self._trying_ended = process.finished.connect(lambda code, _status: self._tried(process, code))
        self.trying = process

    def _tried(self, process: QProcess, code: int) -> None:
        shell = self.shell
        if self.trying is not process:
            return
        self.trying = None
        process.deleteLater()
        if self.restarting_trial:
            self.restarting_trial = False
            self.keep_trying(self.launch_trial(shell.document.path))
            shell.tell(messages.TRIAL_AGAIN)
            return
        shell.tell(messages.trial_ended(code))
        shell.refresh_service()

    def restart_daemon(self) -> None:
        """
        The daemon that drives the hosted virtual device stops and starts again, so its shutdown and startup sequences
        show on it: the daemon of "Try without a device", or the service.
        """
        if self.trying is not None:
            self.restarting_trial = True
            self.trying.terminate()
            self.shell.tell(messages.TRIAL_STOPPING)
            return
        self.shell.restartService()

    def restart_reason(self) -> str | None:
        """Why `restart_daemon` can't restart the daemon, None when it can."""
        daemon = self.shell.daemon
        if self.trying is not None:
            return None
        if daemon is None:
            return "No daemon runs now."
        if not daemon.systemd:
            return f"This daemon runs outside the service (process {daemon.pid}): restart it where it runs."
        return None

    def use_virtual_device(self) -> None:
        """
        For a daemon that finds no device: `[device] virtual = true`, saved (the daemon takes it when it reloads,
        without a restart), and the virtual device opened here.
        """
        shell = self.shell
        if shell.daemon is None or shell.document.path.resolve() != shell.daemon.config:
            shell.tell("The daemon reads another file: set Virtual on the page Extender of that one.")
            return
        shell.document.set(("device", "virtual"), True)
        shell.editor.edited(Change(Scope.VALUE, ("device", "virtual")))
        if shell.save():
            self.open_virtual_device()

    def open_virtual_device(self) -> None:
        """Hosts the virtual device, for a daemon that waits for it: the mouse on the drawing is a hand on it."""
        shell = self.shell
        if self.hosted is not None:
            return
        hosted = HostedDevice(self.virtual_socket, shell)
        try:
            hosted.start()
        except (AlreadyServed, OSError) as e:
            hosted.deleteLater()
            shell.asker.tell("Virtual device", str(e))
            return
        self.hosted = hosted
        hosted.changed.connect(shell.hostedChanged)
        shell.hostedChanged.emit()
        shell.refresh_preview()
        shell.virtualDeviceOpened.emit()

    def close_virtual_device(self) -> None:
        """Unplugs the hosted virtual device and closes it."""
        hosted, self.hosted = self.hosted, None
        if hosted is None:
            return
        hosted.stop()
        hosted.deleteLater()
        self.shell.hostedChanged.emit()
        self.shell.refresh_preview()

    def switch_to_device(self) -> None:
        """
        The device is plugged in while the daemon drives the virtual one: the daemon goes to the device. With
        `[device] virtual` in the file, it is turned off and the file applied (no restart); the daemon of the window,
        to try without a device, ends instead (the service, started then, takes the device).
        """
        shell = self.shell
        offer = shell.device_offer()
        if offer is None:
            return
        match offer.switch:
            case Switch.TRIAL:
                # ended on purpose: not the message of a daemon that ended (`_tried`)
                trying, self.trying = self.trying, None
                assert trying is not None
                trying.finished.connect(trying.deleteLater)
                trying.terminate()
                shell.tell(messages.TRIAL_ENDING)
                shell.refresh_service()
            case Switch.FILE:
                if shell.daemon is None or shell.document.path.resolve() != shell.daemon.config:
                    shell.tell("The daemon reads another file: turn Virtual off on its page Extender.")
                    return
                if shell.document.modified:
                    question = "Switching saves the file: your other changes too. Save them and switch to the device?"
                    if shell.asker.ask("Switch to the device", question, YES_NO) != YES:
                        return
                shell.document.unset(("device", "virtual"))
                shell.editor.edited(Change(Scope.VALUE, ("device", "virtual")))
                if shell.save():
                    self.close_virtual_device()
            case Switch.RESTART:
                # nothing the window can do: the bar says so
                return

    def release(self, hand_over: bool) -> None:
        """
        The window closes: the virtual device is unplugged. The trial daemon goes on in the next window when
        `hand_over` (a new zoom, see `Session`), and ends otherwise.
        """
        self.close_virtual_device()
        if self.trying is not None and hand_over:
            # the next window takes it over (see `Shell.session`): its end is no longer this window's
            self.trying.finished.disconnect(self._trying_ended)
            self.trying.setParent(None)  # pyright: ignore[reportArgumentType]
        elif self.trying is not None:
            trying, self.trying = self.trying, None
            trying.terminate()
            trying.waitForFinished(3000)
