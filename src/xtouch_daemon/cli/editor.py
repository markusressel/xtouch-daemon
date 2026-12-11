"""
The GUI, the editor of the configuration (`gui`), which needs the extra `gui`.
"""

import logging
import sys
from pathlib import Path

import click

from xtouch_daemon import __version__
from xtouch_daemon.cli.options import CONFIG_OPTION
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.files import default_config_path
from xtouch_daemon.gui.splash import Splash, StartTimes, process_age, starting

GUI_PACKAGES = ("PyQt6", "qtawesome", "qtpy", "tomlkit")
GUI_MISSING = """\
the GUI needs the gui extra: on Arch Linux, install the package xtouch-daemon-gui-bin and start xtouch-daemon-gui;
from the checkout, install xtouch-daemon with the extra:
  uv tool install --force './xtouch-daemon[gui]'"""


PAGES = ("mixer", "slots", "channels", "states", "settings")
"""The pages `--page` opens the window on (`gui.quick.app.PAGES`)."""


@click.command()
@CONFIG_OPTION
@click.option(
    "--page",
    type=click.Choice(PAGES),
    default=None,
    help="Open the window on this page, e.g. `mixer` (by default the page it showed last).",
)
def gui(config_path: Path | None, page: str | None) -> None:
    """Edit the configuration in a window, and apply it (needs the gui extra)."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    age = process_age()
    # before anything of Qt: on a cold start, loading Qt takes seconds
    splash = Splash.show(__version__)
    times = StartTimes(age, tell=splash.tell)
    times.mark("the splash screen")
    starting(times)
    try:
        try:
            with times.step("Loading Qt and the modules of the GUI"):
                from xtouch_daemon.gui.quick.app import run_quick
        except ImportError as e:
            if e.name is None or e.name.split(".")[0] not in GUI_PACKAGES:
                raise
            raise click.ClickException(GUI_MISSING) from e
        times.mark("the modules of the GUI")
        code = run_quick(config_path or default_config_path(), times, splash.hide, page)
    except ConfigError as e:
        raise click.ClickException(str(e)) from e
    finally:
        starting(None)
        splash.close()
    sys.exit(code)
