"""
What holds each channel, member and slot, and the timers that run: the explanation of a step of the simulation.
"""

from tests.support.slots import scene
from xtouch_daemon.live.messages import HoldReason, Pending
from xtouch_daemon.slots.holds import Holds
from xtouch_daemon.slots.inputs import Observation
from xtouch_daemon.slots.simulation import Simulation

CONFIG = """
[channel.chat]
type = "apps"
match = ["telegram"]
keep_while_visible = true
present_after = 5
absent_after = 20

[channel.out]
type = "output"

[state.call]
processes = ["zoom"]
delay_on = 3

[pool.apps]
hold = 5

[slots]
1 = ["chat if present", "apps"]
2 = ["out if call", "-"]
3 = "-"
4 = "-"
5 = "-"
6 = "-"
7 = "-"
8 = "-"
"""


def holds(simulation: Simulation) -> Holds:
    return Holds(simulation, lambda moment: moment)


def test_a_channel_with_present_after_waits_while_it_plays():
    simulation = Simulation(scene(CONFIG))
    simulation.step(Observation(), 0)
    simulation.step(Observation(playing=("Telegram",)), 10)
    chat = holds(simulation).channel("chat")
    assert not chat.present
    assert chat.reasons == (HoldReason("playing", "Telegram"),)
    assert chat.pending == Pending(True, 10, 15)


def test_a_paused_player_is_the_reason_not_its_application_that_plays():
    simulation = Simulation(scene(CONFIG))
    simulation.step(Observation(), 0)
    # the Observer keeps the application of a paused player in `playing`
    paused = frozenset({"telegram", "/usr/bin/telegram-desktop --some-flag"})
    simulation.step(Observation(playing=("Telegram",), paused=paused), 10)
    assert holds(simulation).channel("chat").reasons == (HoldReason("paused", "telegram"),)


def test_a_window_holds_a_channel_that_stopped_playing():
    simulation = Simulation(scene(CONFIG))
    window = frozenset({"telegram"})
    simulation.step(Observation(), 0)
    simulation.step(Observation(playing=("Telegram",)), 10)
    simulation.step(Observation(playing=("Telegram",)), 15)
    simulation.step(Observation(visible=window), 16)
    chat = holds(simulation).channel("chat")
    assert chat.present
    assert chat.reasons == (HoldReason("window", "telegram"),)
    assert chat.pending is None
    # the window is gone: absent_after runs
    simulation.step(Observation(), 17)
    assert holds(simulation).channel("chat").pending == Pending(False, 17, 37)


def test_an_application_without_a_channel_stays_for_the_hold_of_its_pool():
    simulation = Simulation(scene(CONFIG))
    simulation.step(Observation(playing=("Spotify",)), 0)
    view = holds(simulation).members()["app:Spotify"]
    assert view.reasons == (HoldReason("playing", "Spotify"),)
    assert view.pending is None
    simulation.step(Observation(), 10)
    stopped = holds(simulation).members()["app:Spotify"]
    assert stopped.reasons == (HoldReason("hold", "Spotify"),)
    assert stopped.pending == Pending(False, 10, 15)


def test_a_state_tells_its_delay_and_a_slot_what_holds_it():
    simulation = Simulation(scene(CONFIG))
    zoom = Observation(processes=frozenset({"zoom"}))
    simulation.step(Observation(), 0)
    simulation.step(zoom, 10)
    assert holds(simulation).states() == {"call": Pending(True, 10, 13)}
    simulation.step(zoom, 13)
    explain = holds(simulation)
    slot = explain.slot(2, {"out": explain.channel("out")}, {})
    assert slot is not None
    assert slot.subject == "out"
    assert slot.reasons == (HoldReason("always", ""), HoldReason("state", "call"))


def test_what_a_slot_shows_when_its_channel_goes():
    simulation = Simulation(scene(CONFIG))
    simulation.step(Observation(playing=("Telegram", "Spotify")), 0)
    result = simulation.result
    assert result is not None
    assert str(result.slots[1]) == "chat"
    then = holds(simulation).then(1)
    assert then is not None
    # without the channel, `chat if present` doesn't hold and the slot falls through to the pool
    assert str(then) == "apps:Spotify"
