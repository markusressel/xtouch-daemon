"""The words of the timers of the holds ("Coming up")."""

from xtouch_daemon.gui.domain.holds import chip, reason_text, span, timer_words, upcoming
from xtouch_daemon.live.messages import HoldReason, HoldView, Pending, SlotsState, SlotView, StateView


def test_a_time_left_is_rounded_up_in_the_biggest_units():
    assert [span(value) for value in (0, 0.2, 12, 65, 120, 3780)] == [
        "0 s",
        "1 s",
        "12 s",
        "1 min 5 s",
        "2 min",
        "1 h 3 min",
    ]


def test_the_timers_come_soonest_first_in_sentences():
    leaving = HoldView("app:telegram", True, (HoldReason("hold", "window hidden"),), Pending(False, 90.0, 112.0))
    waiting = HoldView("app:Spotify", True, (), Pending(False, 95.0, 130.0))
    state = StateView("gaming", True, False, None, None, "auto", pending=Pending(False, 100.0, 104.0))
    on_slot = SlotView(3, 0, None, None, "app:telegram", (), leaving)
    slots = SlotsState("default", None, (on_slot,), (state,), {}, holds=(leaving, waiting))
    assert [(item.key, item.text) for item in upcoming(slots, 100.0)] == [
        ("state:gaming", "gaming turns off in 4 s"),
        ("app:telegram", "telegram leaves slot 3 in 12 s (window hidden)"),
        ("app:Spotify", "Spotify waits for a slot, gone in 30 s"),
    ]
    assert upcoming(SlotsState("default", None, (), (), {}), 100.0) == []
    assert timer_words(leaving, 100.0) == "leaves in 12 s if nothing changes"


def test_a_channel_that_needs_nothing_reads_as_available_not_as_always_shown():
    always = HoldReason("always", "")
    assert chip(HoldView("speakers", True, (always,))) == ("pin-outline", "available")
    assert reason_text(always).startswith("Always available")
    assert reason_text(HoldReason("playing", "Brave")) == "Brave plays"
