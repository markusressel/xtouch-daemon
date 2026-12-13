"""
What a control of a strip does, in a line for the tooltip of the virtual device (`StripState.controls`): the code that
acts describes itself, so the window computes nothing. Written as the help of an option: what changes, as the user sees
it.
"""

from xtouch_daemon.config.bindings import EasyEffectsBinding, RunAction, ServiceAction
from xtouch_daemon.config.buttons import ButtonSetup, LaunchAction
from xtouch_daemon.slots.model import Launch

type ButtonAction = str | LaunchAction | Launch | RunAction | ServiceAction | EasyEffectsBinding


def action_text(action: ButtonAction) -> str | None:  # noqa: C901  # a dispatch: one case per action
    """What a button action does, in a clause that starts with a verb; None for one that does nothing."""
    match action:
        case LaunchAction() | Launch():
            return "starts a program"
        case RunAction():
            return "runs a program of your own"
        case ServiceAction():
            return f"calls {action.service} in Home Assistant"
        case EasyEffectsBinding(easyeffects="preset"):
            return f"loads the preset {action.preset} in EasyEffects"
        case EasyEffectsBinding(easyeffects="effects"):
            return "switches the effects of EasyEffects on or off"
        case EasyEffectsBinding():
            return f"switches {action.easyeffects.replace('_', ' ')} of EasyEffects"
        case "off":
            return None
        case "default":
            return "makes the shown sound device the default"
        case "next":
            return "shows the next one"
        case "profile":
            return "switches the sound card to its next profile"
        case "launch":
            return "starts the application"
        case "talk":
            return "unmutes while held (push to talk)"
        case "mute_others":
            return "mutes the other strips while held"
        case "homeassistant":
            return "sends an event to Home Assistant"
        case "cycle_modes":
            return "switches to the next mode"
        case str() if action.startswith("mode:"):
            return f"switches to the mode {action.removeprefix('mode:')}"
        case str() if action.startswith("toggle:"):
            return f"toggles the state {action.removeprefix('toggle:')}"
        case _:
            return None


def sentence(text: str) -> str:
    """`text` as a sentence: its first letter in capitals, a full stop at the end."""
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def button_text(setup: ButtonSetup) -> str | None:
    """What a press and a hold of a button do (`Press: ... Hold: ...`); None for a button that does nothing."""
    press, hold = action_text(setup.press), action_text(setup.hold)
    if press is None and hold is None:
        return None
    if hold is None:
        text = sentence(press or "")
    elif press is None:
        text = f"Hold: {hold}."
    else:
        text = f"Press: {press}. Hold: {hold}."
    # its name in the configuration first, e.g. "Black: Runs a program of your own."
    return f"{setup.label}: {text}" if setup.label else text
