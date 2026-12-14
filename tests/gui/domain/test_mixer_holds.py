"""The applications the mixer holds after their streams went: how long, why, and the volume set meanwhile."""

import math

from xtouch_daemon.audio.model import Stream
from xtouch_daemon.gui.domain.mixer_holds import ENDED_HOLD, Apply, StreamHolds, hide_text, hold_timer
from xtouch_daemon.live.messages import KeptApp

BRAVE = Stream(7, "Brave", "brave", 60, False, False, sink="phones", media="lofi")
SPOTIFY = Stream(8, "Spotify", "spotify", 90, False, False)


def held(holds: StreamHolds) -> list[tuple[str, bool, float, float]]:
    return [(h.app, h.paused, h.since, h.until) for h in holds.held]


def test_an_ended_stream_stays_a_while_and_then_goes():
    holds = StreamHolds()
    holds.update([BRAVE, SPOTIFY], frozenset(), 0.0)

    holds.update([SPOTIFY], frozenset(), 100.0)
    assert held(holds) == [("Brave", False, 100.0, 100.0 + ENDED_HOLD)]
    assert holds.held[0].stream.volume == 60  # what it had, as a paused row
    assert holds.deadline() == 100.0 + ENDED_HOLD

    holds.update([SPOTIFY], frozenset(), 100.0 + ENDED_HOLD)
    assert holds.held == ()


def test_a_paused_player_keeps_its_application_as_long_as_it_stays_paused():
    holds = StreamHolds()
    holds.update([BRAVE], frozenset(), 0.0)

    holds.update([], frozenset({"brave"}), 10.0)
    holds.update([], frozenset({"brave"}), 10.0 + 24 * 3600)

    # as the daemon keeps its strip: no time of its own
    assert held(holds) == [("Brave", True, 10.0, math.inf)]
    assert holds.deadline() is None
    assert hold_timer(holds.held[0], 20.0)["text"] == "Paused"


def test_the_daemon_tells_what_it_keeps_and_the_row_stays_at_least_as_long():
    holds = StreamHolds()
    holds.update([BRAVE], frozenset(), 0.0, daemon=())

    # a `hold` of 60 s in the daemon: longer than the mixer's own time
    holds.update([], frozenset(), 10.0, daemon=(KeptApp("Brave", False, 70.0),))
    holds.update([], frozenset(), 60.0, daemon=(KeptApp("Brave", False, 70.0),))
    assert held(holds) == [("Brave", False, 10.0, 70.0 + ENDED_HOLD)]
    assert holds.deadline() is None  # the daemon's next view ends it

    holds.update([], frozenset(), 70.0, daemon=())
    assert held(holds) == [("Brave", False, 70.0, 70.0 + ENDED_HOLD)]
    holds.update([], frozenset(), 70.0 + ENDED_HOLD, daemon=())
    assert holds.held == ()


def test_a_player_that_closes_ends_the_hold_soon():
    holds = StreamHolds()
    holds.update([BRAVE], frozenset(), 0.0)
    holds.update([], frozenset({"brave"}), 10.0)

    holds.update([], frozenset(), 20.0)

    assert held(holds) == [("Brave", False, 20.0, 20.0 + ENDED_HOLD)]


def test_a_volume_set_while_held_goes_to_the_next_stream_once_and_starts_the_time_again():
    holds = StreamHolds()
    holds.update([BRAVE], frozenset(), 0.0)
    holds.update([], frozenset(), 1.0)

    assert holds.want("Brave", 5.0, volume=40)
    assert holds.want("Brave", 6.0, muted=True)
    assert not holds.want("Spotify", 6.0, volume=10)  # not held
    assert held(holds) == [("Brave", False, 6.0, 6.0 + ENDED_HOLD)]
    assert (holds.held[0].stream.volume, holds.held[0].stream.muted) == (40, True)

    back = Stream(9, "Brave", "brave", 60, False, False)
    assert holds.update([back], frozenset(), 8.0) == [Apply(9, 40, True)]
    assert holds.update([back], frozenset(), 9.0) == []
    assert holds.held == ()


def test_the_badge_counts_seconds_under_a_minute_and_minutes_above():
    assert hide_text(7.2) == "8 s"
    assert hide_text(252) == "4:12"
    assert hide_text(-3) == "0 s"
    holds = StreamHolds()
    holds.update([BRAVE], frozenset(), 0.0)
    holds.update([], frozenset(), 100.0)
    timer = hold_timer(holds.held[0], 104.0)
    assert (timer["share"], timer["ms"], timer["text"]) == (0.6, 6000.0, "Ended · 6 s")
