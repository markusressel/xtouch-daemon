"""
The delays, and the presence of channels and pools in an observation.
"""

from collections.abc import Iterable

import pytest

from tests.support.slots import attendees, scene
from xtouch_daemon.slots import inputs as inputs_module
from xtouch_daemon.slots.inputs import Observation, Presence, excluded, owner_of, pool_present, present_now
from xtouch_daemon.slots.timing import Delayed

SCENE = """
[channel.out]
type = "output"

[channel.buds]
type = "output"
device = "bluez_output.*"
absent_after = 1

[channel.mic]
type = "input"
choices = [{ device = "alsa_input.mic" }, { device = "usb_mic" }]

[channel.browser]
type = "apps"
match = ["firefox"]
tags = ["media"]

[channel.voip]
type = "apps"
match = ["discord", "fire"]
in_pool = false

[channel.alice]
type = "person"
person = ["Alice", "alice-phone"]

[channel.lights]
type = "homeassistant"

[pool.apps]
exclude = ["speech-dispatcher"]

[pool.media]
channels = ["#media"]
"""


def test_the_first_baseline_then_delays():
    delayed = Delayed(2, 30)
    assert not delayed.update(True, 0)
    assert delayed.value
    # off only after 30 s, and a return in between changes nothing
    assert not delayed.update(False, 1)
    assert delayed.deadline() == 31
    assert not delayed.update(True, 20)
    assert delayed.deadline() is None
    assert not delayed.update(False, 40)
    assert delayed.update(False, 70)
    assert not delayed.value
    # on after 2 s: a join tone of 1 s is nothing
    delayed.update(True, 80)
    delayed.update(False, 81)
    assert not delayed.value
    delayed.update(True, 90)
    assert delayed.update(True, 92)


def test_channels_are_present_while_they_have_something_to_control():
    read = scene(SCENE)
    nothing = Observation()
    there = Observation(
        playing=("Firefox",), devices=frozenset({"bluez_output.7C", "usb_mic"}), people=attendees("alice-phone")
    )

    def present(observation: Observation) -> set[str]:
        return {name for name, c in read.channels.items() if present_now(name, c, observation, read.taken_before(name))}

    assert present(nothing) == {"out", "lights"}
    # Firefox matches voip too ("fire"), but it is browser's, the first apps channel that takes it
    assert present(there) == {"out", "buds", "mic", "browser", "alice", "lights"}
    assert "voip" in present(Observation(playing=("discord",)))
    # a paused media player of its processes, without a stream (a browser ends it after a pause)
    assert "browser" in present(Observation(paused=frozenset({"firefox"})))
    # Firefox's player is browser's, though "fire" of voip takes it too
    assert "voip" not in present(Observation(paused=frozenset({"firefox"})))


def test_a_channel_that_needs_a_player_ignores_sound_without_one():
    read = scene('[channel.chat]\ntype = "apps"\nmatch = ["Telegram"]\nneeds_player = true\n')
    chat = read.channels["chat"]
    # a notification: a stream, no media player
    assert not present_now("chat", chat, Observation(playing=("Telegram",)))
    assert present_now("chat", chat, Observation(playing=("Telegram",), players=frozenset({"telegram"})))
    # still there while its player is paused, also without a stream
    assert present_now("chat", chat, Observation(paused=frozenset({"telegram"}), players=frozenset({"telegram"})))


def test_presence_keeps_a_channel_for_absent_after():
    read = scene(SCENE)
    presence = Presence(read)
    assert "browser" in presence.update(Observation(playing=("firefox",), devices=frozenset({"bluez_output.1"})), 0)
    present = presence.update(Observation(), 1)
    assert {"browser", "buds"} <= present
    assert presence.deadline() == 2  # buds has its own absent_after
    assert "buds" not in presence.update(Observation(), 2)
    assert "browser" not in presence.update(Observation(), 4)
    assert presence.deadline() is None


def test_a_channel_with_present_after_ignores_short_sounds():
    read = scene(
        """
[channel.chat]
type = "apps"
match = ["telegram"]
present_after = 5
"""
    )
    presence = Presence(read)
    ding, nothing = Observation(playing=("Telegram",)), Observation()
    assert presence.update(nothing, 0) == frozenset()
    # a notification of a second: never present, and apps doesn't take it meanwhile
    assert presence.update(ding, 10) == frozenset()
    assert presence.deadline() == 15
    assert not pool_present(read, "apps", ding, frozenset())
    assert presence.update(nothing, 11) == frozenset()
    # a voice message: present after 5 seconds
    presence.update(ding, 20)
    assert presence.update(ding, 24) == frozenset()
    assert presence.update(ding, 25) == {"chat"}


def test_a_window_you_can_see_keeps_a_channel_with_keep_while_visible():
    read = scene(
        """
[channel.chat]
type = "apps"
match = ["telegram"]
keep_while_visible = true
absent_after = 5

[channel.player]
type = "apps"
match = ["mpv"]
"""
    )
    presence = Presence(read)
    window = frozenset({"telegram", "mpv"})
    assert presence.update(Observation(), 0) == frozenset()
    # a window alone makes no channel present
    assert presence.update(Observation(visible=window), 1) == frozenset()
    assert presence.update(Observation(playing=("Telegram", "mpv"), visible=window), 2) == {"chat", "player"}
    # the video ended: its window keeps chat, absent_after counts for player (without the option)
    assert presence.update(Observation(visible=window), 3) == {"chat", "player"}
    assert presence.update(Observation(visible=window), 60) == {"chat"}
    # the window is gone: absent_after counts from then
    assert presence.update(Observation(), 61) == {"chat"}
    assert presence.update(Observation(), 66) == frozenset()


def test_which_channel_has_an_application_and_what_auto_never_takes():
    read = scene(SCENE)
    assert owner_of(read, "firefox") == "browser"
    assert owner_of(read, "discord") == "voip"
    assert owner_of(read, "spotify") is None
    assert excluded(read, "Speech-Dispatcher")
    assert excluded(read, "discord")
    assert not excluded(read, "firefox")
    assert not excluded(read, "spotify")


def test_the_channel_of_an_application_is_matched_once_per_scene(monkeypatch: pytest.MonkeyPatch):
    # the resolver asks for each application many times a step: the scene keeps the answers
    read = scene(SCENE)
    calls: list[str] = []
    matches = inputs_module.app_matches

    def counted(app: str, parts: Iterable[str]) -> bool:
        calls.append(app)
        return matches(app, parts)

    monkeypatch.setattr(inputs_module, "app_matches", counted)
    answers = [(owner_of(read, app), excluded(read, app)) for app in ("firefox", "discord", "spotify")]
    matched = len(calls)
    assert [(owner_of(read, app), excluded(read, app)) for app in ("firefox", "discord", "spotify")] == answers
    assert len(calls) == matched
    # it keeps a bounded number of answers
    monkeypatch.setattr(inputs_module, "MEMO_SIZE", 2)
    assert [owner_of(read, app) for app in ("discord", "vlc", "firefox")] == ["voip", None, "browser"]
    assert len(read.memo) <= 2
    # another scene (a reload) matches anew
    assert owner_of(scene(SCENE.replace('match = ["firefox"]', 'match = ["chromium"]')), "firefox") == "voip"


def test_pools_are_present_before_slots_are_assigned():
    read = scene(SCENE)
    assert not pool_present(read, "auto", Observation(playing=("discord", "speech-dispatcher")), frozenset())
    browser = Observation(playing=("discord", "firefox"))
    assert pool_present(read, "auto", browser, frozenset({"browser"}))
    # the browser stopped long enough to be absent: the hold of the pool doesn't keep it
    assert not pool_present(read, "auto", browser, frozenset())
    # people share the slots of auto: anyone in the voice chat (before the slots are assigned)
    assert pool_present(read, "auto", Observation(people=attendees("Alice")), frozenset())
    # not someone whose person channel never goes into auto
    hidden = scene('[channel.alice]\ntype = "person"\nperson = "Alice"\nin_pool = false\n')
    assert not pool_present(hidden, "auto", Observation(people=attendees("Alice")), frozenset())
    assert not pool_present(read, "media", Observation(), frozenset({"out"}))
    assert pool_present(read, "media", Observation(), frozenset({"browser"}))


def test_a_custom_channel_is_present_unless_its_program_says_otherwise():
    read = scene(
        """
[channel.screen]
type = "custom"
tags = ["screens"]

[channel.lamp]
type = "custom"

[pool.screens]
channels = ["#screens"]
"""
    )
    away = Observation(absent=frozenset({"screen"}))
    assert present_now("screen", read.channels["screen"], Observation())
    assert not present_now("screen", read.channels["screen"], away)
    assert present_now("lamp", read.channels["lamp"], away)
    presence = Presence(read)
    assert presence.update(Observation(), 0) == {"screen", "lamp"}
    # it stays `absent_after`, as any channel
    assert presence.update(away, 1) == {"screen", "lamp"}
    assert presence.update(away, 4) == {"lamp"}
    assert not pool_present(read, "screens", away, presence.update(away, 5))
    assert pool_present(read, "screens", Observation(), presence.update(Observation(), 6))
