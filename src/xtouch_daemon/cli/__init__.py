"""
The command line: running the daemon, and the tools around it (configuration, devices, applications, a test). Each
module has the commands of one topic; `main` puts them together.
"""

import importlib

import click

from xtouch_daemon import __version__
from xtouch_daemon.cli.root import ALLOWED_AS_ROOT, not_as_root

COMMANDS = {
    "agent-guide": "configuration:agent_guide",
    "channel": "channels:channel",
    "check-config": "configuration:check_config",
    "gui": "editor:gui",
    "init-config": "configuration:init_config",
    "install-service": "service:install_service",
    "list-apps": "sound:list_apps",
    "list-devices": "sound:list_devices",
    "mixer": "mixer:mixer",
    "mode": "modes:mode",
    "mumble-plugin": "mumble:mumble_plugin",
    "observe": "slots:observe",
    "presets": "configuration:presets_command",
    "reload": "modes:reload",
    "run": "daemon:run",
    "schema": "configuration:schema",
    "simulate": "slots:simulate",
    "sleep": "modes:sleep",
    "status": "modes:status",
    "teamspeak-plugin": "teamspeak:teamspeak_plugin",
    "test": "daemon:test",
    "virtual-device": "simulator:virtual_device",
    "why": "modes:why",
}
"""
The commands, by name: their module in this package and their function. A command imports its module only when it
runs (or the help lists it): `status` or `mode`, run from a hotkey or a bar, don't wait for the sound server's
library, MQTT and the daemon.
"""

ALIASES = {"ch": "channel"}
"""Short names of commands, for a hotkey or a bar; the help lists only the long ones."""


class _Commands(click.Group):
    """The commands of COMMANDS, imported when asked for, and their `ALIASES`."""

    def list_commands(self, ctx: click.Context) -> list[str]:
        return sorted(COMMANDS)

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        name = ALIASES.get(cmd_name, cmd_name)
        if name not in self.commands and name in COMMANDS:
            module, function = COMMANDS[name].split(":")
            command = getattr(importlib.import_module(f"{__name__}.{module}"), function)
            assert command.name == name, f"{COMMANDS[name]} is the command {command.name}"
            # the commands that start the daemon or run configured commands, and new ones: not as root
            self.add_command(command if name in ALLOWED_AS_ROOT else not_as_root(command))
        return self.commands.get(name)


@click.group(cls=_Commands, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, "-V", "--version", prog_name="xtouch-daemon")
def main() -> None:
    """Use a Behringer X-Touch Extender as a hardware mixer for PipeWire."""
