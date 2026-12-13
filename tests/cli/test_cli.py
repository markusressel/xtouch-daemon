"""
The command: its help and version.
"""

import json
import subprocess
import sys

from tests.support.cli import invoke

HEAVY = ("PyQt6", "pulsectl", "dbus_fast", "aiomqtt", "paho", "websockets", "prometheus_client")
"""Libraries a command imports only when it needs them: Qt, the sound server, D-Bus, MQTT, Home Assistant, metrics."""


def test_without_a_command_the_help_is_shown() -> None:
    result = invoke()
    assert "Use a Behringer X-Touch Extender as a hardware mixer for PipeWire." in result.output


def test_a_command_imports_only_what_it_needs() -> None:
    # in a fresh interpreter: `status` and `mode` run from hotkeys and bars, and start faster without these
    code = f"""
import json, sys
from xtouch_daemon.cli import COMMANDS, main
for name in ("status", "mode", "why"):
    main.get_command(None, name)
light = sorted(name for name in {HEAVY!r} if name in sys.modules)
for name in COMMANDS:
    main.get_command(None, name)
print(json.dumps([light, "PyQt6" in sys.modules]))
"""
    output = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    light, qt = json.loads(output)
    assert light == []
    # the GUI's commands import Qt only when they run
    assert not qt
