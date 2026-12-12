"""
The command line: running the daemon, and the tools around it (configuration, devices, applications, a test). Each
module has the commands of one topic; `main` puts them together.
"""

import click

from xtouch_daemon import __version__
from xtouch_daemon.cli.channels import channel
from xtouch_daemon.cli.configuration import check_config, init_config, schema
from xtouch_daemon.cli.daemon import run, test
from xtouch_daemon.cli.editor import gui
from xtouch_daemon.cli.mixer import mixer
from xtouch_daemon.cli.modes import mode, status, why
from xtouch_daemon.cli.mumble import mumble_plugin
from xtouch_daemon.cli.root import ALLOWED_AS_ROOT, not_as_root
from xtouch_daemon.cli.service import install_service
from xtouch_daemon.cli.simulator import virtual_device
from xtouch_daemon.cli.slots import observe, simulate
from xtouch_daemon.cli.sound import list_apps, list_devices
from xtouch_daemon.cli.teamspeak import teamspeak_plugin

ALIASES = {"ch": "channel"}
"""Short names of commands, for a hotkey or a bar; the help lists only the long ones."""


class _Commands(click.Group):
    """The commands, and their `ALIASES`."""

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        return super().get_command(ctx, ALIASES.get(cmd_name, cmd_name))


@click.group(cls=_Commands, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, "-V", "--version", prog_name="xtouch-daemon")
def main() -> None:
    """Use a Behringer X-Touch Extender as a hardware mixer for PipeWire."""


for command in (
    channel,
    check_config,
    gui,
    init_config,
    install_service,
    list_apps,
    list_devices,
    mixer,
    mode,
    mumble_plugin,
    observe,
    run,
    schema,
    simulate,
    status,
    teamspeak_plugin,
    test,
    virtual_device,
    why,
):
    # the commands that start the daemon or run configured commands, and new ones: not as root
    main.add_command(command if command.name in ALLOWED_AS_ROOT else not_as_root(command))
