"""
What the footer shows besides the status line: the pill of the sound server, the pill of the changes and the control
Preview. The functions build complete dictionaries, so QML binds every key without a guard.
"""

from typing import Any

from xtouch_daemon.gui.domain.live_preview import Place
from xtouch_daemon.gui.domain.status import Reason, Status, Tone

AUDIO_ICONS = {"output": "speaker", "input": "microphone", "application": "play-circle-outline"}
"""The icons of what the sound server has, in its pill: outputs, inputs, applications that play."""
PLACE_TEXTS = {Place.GUI: "In the GUI", Place.DEVICE: "On the device", Place.OFF: "Off"}
"""The positions of the control "Preview", from the left."""
PLACE_TIPS = {
    Place.GUI: (
        "Shows the changes, and Simulate while it is open, here in the window: on a twin of the device in the daemon. "
        "The device keeps running the saved file."
    ),
    Place.DEVICE: (
        "Runs the changes, and Simulate while it is open, on the device before they are saved: the device changes. "
        "It runs the saved file again once you pick another place or close the window."
    ),
    Place.OFF: (
        "Shows the device as it is: it runs the saved file. The changes show nowhere until you save them or pick "
        "another place."
    ),
}
"""What each position of the control "Preview" does."""


def more(tip: str) -> str:
    """The tip of a pill that opens a popover: its first paragraph, and that a click tells more."""
    return f"{tip.split(chr(10) * 2)[0]}\n\nClick for details."


def audio_pill(
    text: str, tone: str = Tone.NEUTRAL.value, tip: str = "", parts: list[dict[str, str]] | None = None, name: str = ""
) -> dict[str, Any]:
    """The pill of the sound server for the footer, always complete: `parts` are the icons and counts after its text."""
    return {"text": text, "tone": tone, "tip": tip, "parts": parts or [], "name": name or text}


def place_buttons(reasons: dict[Place, Reason | None], current: Place) -> list[dict[str, Any]]:
    """The positions of the control Preview: each with whether it can be picked and the tip (with why not)."""
    places: list[dict[str, Any]] = []
    for place, text in PLACE_TEXTS.items():
        reason = reasons.get(place)
        tip = PLACE_TIPS[place] if reason is None else f"{reason.why}\n\n{PLACE_TIPS[place]}"
        places.append(
            {"value": place.value, "text": text, "enabled": reason is None, "checked": place == current, "tip": tip}
        )
    return places


def footer_bar(
    audio: dict[str, Any],
    changes: Status | None = None,
    preview_shown: bool = False,
    places: list[dict[str, Any]] | None = None,
    message: str = "",
    restart: bool = False,
) -> dict[str, Any]:
    """What the footer shows besides the status line, always complete (QML binds every key without a guard)."""
    pill = {"text": "", "tone": Tone.NEUTRAL.value, "tip": ""}
    if changes is not None:
        pill = {"text": changes.text, "tone": changes.tone.value, "tip": more(changes.tip)}
    return {
        "audio": audio,
        "changes": pill,
        "previewShown": preview_shown,
        "places": places or [],
        "message": message,
        "restart": restart,
    }
