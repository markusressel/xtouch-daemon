"""
The libraries a command of the CLI imports only when it needs them: the test of the imports of the commands
(`tests/cli/test_cli.py`) and `just bench` (`scripts/bench.py`) check the same ones.
"""

HEAVY = (
    "PyQt6",
    "pulsectl",
    "dbus_fast",
    "aiomqtt",
    "paho",
    "websockets",
    "prometheus_client",
    "haad_mqtt_autodiscovery",
)
"""Qt, the sound server, D-Bus, MQTT, Home Assistant's WebSocket and its MQTT discovery, the metrics."""
