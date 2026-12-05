"""
Which code a program runs, so the GUI can tell when it and the daemon run different code: an installed package by its
version; a git checkout by its version and a hash of its source (its version stays the same from commit to commit,
and nothing is built when the source changes).
"""

import hashlib
from functools import cache
from pathlib import Path

from xtouch_daemon import __version__, installed_version

PACKAGE = Path(__file__).resolve().parent.parent
"""The directory of the package `xtouch_daemon`."""


def is_checkout(package: Path = PACKAGE) -> bool:
    """Whether the package runs from a git checkout (`src/xtouch_daemon` of it), not from an installed package."""
    return (package.parent.parent / ".git").exists()


def code_of(version: str, package: Path = PACKAGE) -> str:
    """
    The code in `package` now: `version`, and in a checkout `+` the first 12 digits of a hash of its Python files
    (their paths and their text). About 6 ms in a checkout.
    """
    if not is_checkout(package):
        return version
    digest = hashlib.sha256()
    for path in sorted(package.rglob("*.py")):
        digest.update(path.relative_to(package).as_posix().encode())
        digest.update(path.read_bytes())
    return f"{version}+{digest.hexdigest()[:12]}"


@cache
def running_code() -> str:
    """The code this process runs: the one on disk the first time it is asked, so ask early, as the program starts."""
    return code_of(__version__)


def installed_code() -> str:
    """The code installed now: after an upgrade another one than `running_code()` until the program starts again."""
    return code_of(installed_version())
