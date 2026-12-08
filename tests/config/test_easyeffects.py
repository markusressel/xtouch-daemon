"""`{ easyeffects = ... }` of a button: a preset needs its name, and `led = "press"` shows what the press switches."""

import pytest
from pydantic import ValidationError

from xtouch_daemon.config.bindings import EasyEffectsBinding
from xtouch_daemon.config.buttons import ButtonConfig, ButtonSetup, resolved
from xtouch_daemon.slots.model import ControlsConfig


def test_a_preset_needs_its_name_and_only_a_preset_has_one() -> None:
    with pytest.raises(ValidationError, match="needs the name"):
        EasyEffectsBinding.model_validate({"easyeffects": "preset"})
    with pytest.raises(ValidationError, match="is for"):
        EasyEffectsBinding.model_validate({"easyeffects": "effects", "preset": "night"})


def test_the_led_of_a_press_shows_what_it_switches() -> None:
    effects = EasyEffectsBinding(easyeffects="effects")

    button = ButtonConfig.model_validate({"press": {"easyeffects": "effects"}, "led": "press"})
    assert resolved(button, ButtonSetup()).led == effects

    controls = ControlsConfig.model_validate({"solo": {"easyeffects": "effects"}})
    assert controls.press("solo") == effects
    assert controls.led("solo") == effects
