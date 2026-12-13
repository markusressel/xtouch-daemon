# ruff: noqa: B018, F821
"""
Names vulture (`scripts/quality.py vulture`) takes for dead code that are used, in ways it can't see. The names the
QML uses are added by the script; this file has the rest, each with the reason.
"""

_: object

# pydantic: the configuration of a model
model_config

# the options of `[behavior]` and the secrets of `[mqtt]` and `[homeassistant]`: read with getattr by name
# (`Behavior.pace`, `secret()` in config/sections.py)
startup_sweep_delay
startup_curtain_delay
startup_show_delay
startup_show_step
startup_show_fader
shutdown_sweep_delay
shutdown_curtain_delay
shutdown_show_delay
shutdown_show_step
shutdown_show_fader
password_file
password_env
token_file
token_env

# a field of the colors that theme.py leaves out by name, when it turns the others into QColors
qt_theme

# pulsectl calls it: audio/pulse.py replaces it on its class
_._init_from_struct

# the task of switching the device: kept so that it is not collected while it runs
_._device_switch

# Qt calls them: overrides of its virtual methods
_.incubatingObjectCountChanged
_.mouseUngrabEvent
_.hoverEnterEvent
_.hoverMoveEvent
_.hoverLeaveEvent
_.keyPressEvent
_.highlightBlock
_.roleNames
_.requestPixmap
_.eventFilter

# click calls them: overrides of click.Group (the commands of cli/__init__.py, imported when asked for)
_.list_commands
_.get_command

# the protocol of an async context manager
__aexit__
exc
tb
