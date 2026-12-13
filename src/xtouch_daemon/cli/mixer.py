"""
The mixer (`mixer`, and the command `xtouch-mixer`): a window with the volumes of the applications, outputs and inputs,
and the channels of the running daemon. Needs the extra `gui`.
"""

import logging
import sys

import click

from xtouch_daemon.cli.editor import GUI_PACKAGES
from xtouch_daemon.cli.root import not_as_root

MIXER_MISSING = """\
the mixer needs the gui extra: on Arch Linux, install the package xtouch-daemon-gui-bin and start xtouch-mixer;
from the checkout, install xtouch-daemon with the extra:
  uv tool install --force './xtouch-daemon[gui]'"""


# guarded here, not only by the group of cli/__init__.py: `xtouch-mixer` runs it without the group
@not_as_root
@click.command()
def mixer() -> None:
    """Set the volumes of applications, outputs and inputs, and switch channels, in a window (needs the gui extra)."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    try:
        from xtouch_daemon.gui.quick.mixer.app import run_mixer
    except ImportError as e:
        if e.name is None or e.name.split(".")[0] not in GUI_PACKAGES:
            raise
        raise click.ClickException(MIXER_MISSING) from e
    sys.exit(run_mixer())


def main() -> None:
    """`xtouch-mixer`: the mixer alone, as `xtouch-daemon mixer` (not as root: `not_as_root` above guards it)."""
    mixer(prog_name="xtouch-mixer")
