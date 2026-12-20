"""
The icons of the settings (Material Design icons, the names of `gui/quick/icons.py`): one for each entry of the
navigation of the page Settings (`PAGE_ICONS`) and one for each option of its sections (`OPTION_ICONS`), shown before
their names. A test keeps every option of those sections in here, so a new option gets an icon too.
"""

PAGE_ICONS = {
    "behavior": "tune-variant",
    "aliases": "tag-text-outline",
    "boost": "volume-plus",
    "mqtt": "home-assistant",
    "switching": "gesture-tap-button",
    "voip": "headset",
    "loudness": "waveform",
    "metrics": "chart-line",
    "device": "tune-vertical",
}
"""The icon of each entry of the navigation, by its name."""

_DELAY = "timer-outline"
_STEP = "stairs"
_FADER = "arrow-expand-vertical"

OPTION_ICONS: dict[str, dict[str, str]] = {
    "behavior": {
        "max_volume": "volume-high",
        "unity_at": "equal-box",
        "encoder_step": "rotate-right",
        "reset_volume": "restore",
        "new_app_volume": "volume-plus",
        "meters": "poll",
        "meter_point": "source-branch",
        "meter_smoothing": "chart-bell-curve",
        "meter_fall": "trending-down",
        "meter_dip_hold": "timer-sand",
        "meter_latency": "headphones-bluetooth",
        "follow_focus": "cursor-default-click-outline",
        "hide_streams": "eye-off-outline",
        "mute_led": "volume-off",
    },
    "mqtt": {
        "host": "server-network",
        "port": "ethernet",
        "username": "account-outline",
        "password": "key-outline",
        "password_file": "file-key-outline",
        "password_env": "variable",
        "discovery_prefix": "radar",
        "namespace": "identifier",
        "device_name": "label-outline",
    },
    "homeassistant": {
        "url": "web",
        "token": "key-outline",
        "token_file": "file-key-outline",
        "token_env": "variable",
    },
    "switching": {
        "chord": "gesture-tap-button",
        "banner": "message-text-outline",
        "banner_auto": "message-alert-outline",
        "chord_action": "lightning-bolt-outline",
    },
    "voip": {
        "provider": "headset",
        "participants": "account-group-outline",
        "leveling": "account-voice",
    },
    "boost": {
        "outputs": "speaker",
        "inputs": "microphone",
    },
    "metrics": {
        "enabled": "chart-line",
        "listen": "lan",
        "port": "ethernet",
    },
    "device": {
        "name": "label-outline",
        "virtual": "monitor",
        "touch_required": "gesture-tap",
        "auto_touchless": "hand-back-left-outline",
        "touchless_faders": "hand-back-left-off-outline",
        "touch_faders": "gesture-tap-hold",
        "lcd_top": "format-align-top",
        "lcd_bottom": "format-align-bottom",
        "startup": "power",
        "startup_sweep_delay": _DELAY,
        "startup_curtain_delay": _DELAY,
        "startup_show_delay": _DELAY,
        "startup_show_step": _STEP,
        "startup_show_fader": _FADER,
        "shutdown": "power-off",
        "shutdown_sweep_delay": _DELAY,
        "shutdown_curtain_delay": _DELAY,
        "shutdown_show_delay": _DELAY,
        "shutdown_show_step": _STEP,
        "shutdown_show_fader": _FADER,
        "sleep_wake": "sleep-off",
        "sleep_peek": "timer-sand",
    },
    "faders": {
        "glide": "speedometer",
        "slow_glide": "speedometer-slow",
        "ease_in": "chart-bell-curve-cumulative",
        "bottom_clearance": "arrow-collapse-down",
        "top_clearance": "arrow-collapse-up",
    },
}
"""The icon of each option of the sections of the page Settings, by section and option."""


def option_icon(section: str, option: str) -> str:
    """The icon of an option of a section of the settings; "" for one of another section."""
    return OPTION_ICONS.get(section, {}).get(option, "")
