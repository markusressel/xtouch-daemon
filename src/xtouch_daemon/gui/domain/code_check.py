"""
Whether the window runs older code than is installed: after an upgrade of the package (or a change to the git
checkout it runs from) it checks the file with what it knew when it started, and may find problems in a file the
daemon takes. See `system.code` for what "code" is.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from xtouch_daemon.live.messages import Snapshot, text_hash


def version_of(code: str) -> str:
    """The version in a code (`0.3.0+1a2b3c4d5e6f` is `0.3.0`)."""
    return code.split("+", 1)[0]


@dataclass
class Codes:
    """The code the window runs, and the one installed now."""

    gui: str
    """The code the window runs (`running_code()`, from its start)."""
    installed: Callable[[], str]
    """The code installed now (`system.code.installed_code`)."""
    checkout: bool
    """Whether it runs from a git checkout, where `installed` hashes the source (about 6 ms) instead of a version."""
    _hashed: tuple[str, str] | None = field(default=None, init=False)
    """In a checkout: the code of the daemon the source was hashed for, and the code it found."""

    def now(self, daemon: str | None) -> str:
        """
        The code installed now, by the daemon's code (`Snapshot.daemon_code`). For a package that is its version,
        read each time. A checkout is hashed again only while the daemon runs other code than the window, once for
        each code of the daemon: a change to the source while both run the same code is no news to either.
        """
        if not self.checkout:
            return self.installed()
        if daemon is None or daemon == self.gui:
            return self.gui
        if self._hashed is None or self._hashed[0] != daemon:
            self._hashed = (daemon, self.installed())
        return self._hashed[1]


def gui_outdated(codes: Codes, snapshot: Snapshot | None, disk: str | None, problems: bool) -> str:
    """
    What the window says while it runs older code: "" for nothing. `disk` is the text of the file as the window read
    it (None for none), `problems` whether the window finds problems in it.
    """
    if problems and snapshot is not None and disk is not None and snapshot.file_taken == text_hash(disk):
        return (
            "The daemon runs this file, but this window finds problems in it: the window runs older code than the "
            "daemon. Close the GUI and open it again."
        )
    installed = codes.now(snapshot.daemon_code if snapshot is not None else None)
    if installed == codes.gui:
        return ""
    running, now = version_of(codes.gui), version_of(installed)
    if running != now:
        return f"This window runs version {running}, {now} is installed. Close the GUI and open it again."
    return "This window runs older code than the checkout it started from. Close the GUI and open it again."
