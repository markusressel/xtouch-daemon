"""
Why a slot shows what it shows and where a channel is, from the trace in the live view.
"""

from xtouch_daemon.live.messages import HoldReason, HoldView, Pending, SlotsState, SlotView
from xtouch_daemon.slots.why import why, why_channel, why_slot

SLOTS = SlotsState(
    "default",
    None,
    (
        SlotView(1, 0, "browser", None, None, ("shows browser",)),
        SlotView(
            2,
            1,
            None,
            "auto",
            "app:firefox",
            ("browser if call: doesn't hold (call is off)", "browser: on slot 1 (tie, to the left)", "shows auto"),
        ),
        SlotView(3, 0, None, "auto", "app:firefox", ("shows auto:app:firefox",)),
    ),
    (),
    {},
)


def test_why_a_slot_shows_what_it_shows():
    assert why(SLOTS, "2") == (
        "Slot 2: browser if call: doesn't hold (call is off); browser: on slot 1 (tie, to the left); shows auto"
    )
    assert why(SLOTS, "8") == "Slot 8: the daemon tells nothing about it"


def test_the_holds_of_a_slot_and_a_channel_with_their_timers():
    hold = HoldView("chat", True, (HoldReason("window", "Telegram"),), Pending(False, 100.0, 112.0))
    view = SlotView(3, 0, "chat", None, None, ("shows chat",), hold, "app:Spotify")
    slots = SlotsState("default", None, (view,), (), {}, holds=(hold,))
    assert why_slot(slots, 3, now=100.0) == (
        "Slot 3: shows chat; chat stays: window Telegram; leaves in 12 s; then shows app:Spotify"
    )
    assert why_channel(slots, "chat", now=110.0).endswith("chat stays: window Telegram; leaves in 2 s")
