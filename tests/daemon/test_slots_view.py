"""
What the live view of the slot engine tells about what holds each slot, and its timers.
"""

from tests.support.audio import output, stream
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.config.files import parse_config
from xtouch_daemon.daemon.slots import SlotEngine
from xtouch_daemon.live.messages import HoldReason, Pending

CONFIG = """
[channel.out]
type = "output"

[state.call]
processes = ["mumble"]
delay_on = 2

[pool.apps]
hold = 5

[slots]
1 = ["out if call", "apps"]
"""

PLAYING = AudioState(
    outputs=(output("speaker", 50),), default_output="speaker", streams=(stream(1, "Spotify", "spotify"),)
)


def test_the_view_tells_the_holds_of_a_slot_and_the_timers_of_states_exactly():
    engine = SlotEngine(parse_config(CONFIG), clock=lambda: 100.0, wall_clock=lambda: 1100.0)
    engine.step(PLAYING, frozenset(), None, frozenset(), 100.0)
    engine.step(PLAYING, frozenset({"mumble"}), None, frozenset(), 100.25)
    view = engine.view()
    assert view is not None
    # the timer of `call` is not rounded to the second
    call = next(state for state in view.states if state.name == "call")
    assert call.pending == Pending(True, 1100.25, 1102.25)
    # slot 1 shows the pool: Spotify plays, nothing runs for it
    assert view.slots[0].hold is not None
    assert view.slots[0].hold.reasons == (HoldReason("playing", "Spotify"),)
    assert [hold.subject for hold in view.holds] == ["out", "app:Spotify"]
    # Spotify stops: the pool holds it for 5 seconds
    engine.step(
        AudioState(outputs=PLAYING.outputs, default_output="speaker"), frozenset({"mumble"}), None, frozenset(), 101.0
    )
    view = engine.view()
    assert view is not None
    held = view.slots[0].hold
    assert held is not None
    assert held.reasons == (HoldReason("hold", "Spotify"),)
    assert held.pending == Pending(False, 1101.0, 1106.0)
    assert view.slots[0].then is None
