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

# the protocol of an async context manager
__aexit__
exc
tb

# BASELINE: dead code found when vulture came (docs/development/quality.md); remove the code, then its line here
SLOT_ACTIONS  # config/buttons.py
hold_of  # gui/domain/holds.py
BUTTON_TITLES  # gui/domain/places.py
lcd_text_off  # gui/domain/tokens.py
_.stripSpacing  # gui/quick/device/drawing.py
_.isPlaying  # gui/quick/device/drawing.py
_.isSimulating  # gui/quick/device/drawing.py
render_drawing  # gui/quick/device/render.py
_.volumeScale  # gui/quick/mixer/backend.py
EDIT_ACTIONS  # gui/quick/pages/base.py
rowsChanged  # gui/quick/pages/settings.py
shownEdit  # gui/quick/pages/slots.py
HELP  # gui/quick/pages/slots_condition.py
load_window_state  # gui/quick/settings.py
save_window_state  # gui/quick/settings.py
ENTRY_COPIED  # gui/quick/window/messages.py
ENTRY_CUT  # gui/quick/window/messages.py
ENTRY_REMOVED  # gui/quick/window/messages.py
entry_pasted  # gui/quick/window/messages.py
clipboard_empty  # gui/quick/window/messages.py
zoomChanged  # gui/quick/window/shell.py
_.caret  # slots/expressions.py
