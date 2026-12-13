"""
The stream of the live view without a socket: the events of `StreamSource` through the codec, put together again by
a `Follower`, and the mixer and the daemon of different versions.
"""

import dataclasses
import json

from tests.support.hardware import RecordingSurface
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Color
from xtouch_daemon.live.codec import decode_message, encode, encode_event
from xtouch_daemon.live.messages import (
    FEATURES,
    PARTS,
    ChannelView,
    FailingPart,
    Glide,
    MetersChanged,
    PartChanged,
    SlotsState,
    SlotView,
    Snapshot,
    StartStream,
    StreamEvent,
    StreamSnapshot,
    StripChanged,
    VoipState,
    steady,
)
from xtouch_daemon.live.server import StreamQueue, strip_states
from xtouch_daemon.live.stream import Follower, StreamSource


def snapshot_of(surface: RecordingSurface, **changes: object) -> Snapshot:
    snapshot = Snapshot(
        "abc",
        device=True,
        sound_server=True,
        mqtt=None,
        strips=strip_states(surface, 0.0),
        features=FEATURES,
        slots=SlotsState("auto", None, (SlotView(1, 0, "out", None, None, ("shows out",)),), (), {}),
        channels=(ChannelView("out", kind="output", volume=50),),
        voip=VoipState("demo", True, "me", "Lobby", 1, ("Ann",), ("1",)),
    )
    return dataclasses.replace(snapshot, **changes)


def shown(snapshot: Snapshot | None) -> Snapshot | None:
    """What a snapshot tells apart from where its glides are now."""
    return None if snapshot is None else dataclasses.replace(snapshot, strips=steady(snapshot.strips))


def through(event: StreamEvent) -> StreamEvent:
    """The event as a client reads it."""
    message = decode_message(encode_event(event))
    assert isinstance(message, StreamSnapshot | StripChanged | MetersChanged | PartChanged)
    return message


def test_a_client_of_the_stream_sees_every_change_from_the_events_alone(surface: RecordingSurface) -> None:
    source = StreamSource(started=1)
    follower = Follower()
    seen: list[str] = []

    def step(snapshot: Snapshot) -> None:
        for _key, event in source.update(snapshot):
            seen.append(type(event).__name__)
            assert follower.take(through(event)) is None
        assert shown(follower.snapshot) == shown(snapshot)

    step(snapshot_of(surface))
    surface.strips[2].set_text(0, "Mic")
    surface.strips[2].set_color(Color.CYAN)
    step(snapshot_of(surface))
    surface.strips[0].set_meter(10)
    surface.strips[5].set_meter(4)
    step(snapshot_of(surface))
    step(snapshot_of(surface, channels=(ChannelView("out", kind="output", volume=70),), sounding=("out",)))
    gliding = snapshot_of(
        surface,
        channels=(ChannelView("out", kind="output", volume=70),),
        sounding=("out",),
        failing=(FailingPart("meters", "backing off", 1, "KeyError: 'x'"),),
        voip=None,
    )
    step(gliding)
    # a glide that only moves on: nothing to send
    strips = list(gliding.strips)
    strips[1] = dataclasses.replace(strips[1], fader=0.2, glide=Glide(1.0, 0.5, 0.8))
    step(dataclasses.replace(gliding, strips=tuple(strips)))
    strips[1] = dataclasses.replace(strips[1], fader=0.4, glide=Glide(1.2, 0.6, 0.8))
    step(dataclasses.replace(gliding, strips=tuple(strips)))
    # another configuration: the whole snapshot again
    step(snapshot_of(surface, config="def"))

    assert seen == [
        "StreamSnapshot",
        "StripChanged",
        "MetersChanged",
        "PartChanged",
        "PartChanged",
        "PartChanged",
        "PartChanged",
        "StripChanged",
        "StreamSnapshot",
    ]


def test_the_meters_are_one_small_event(surface: RecordingSurface) -> None:
    source = StreamSource(started=1)
    source.update(snapshot_of(surface))
    for strip in surface.strips:
        strip.set_meter(8)

    ((key, event),) = source.update(snapshot_of(surface))

    assert key == "meters"
    assert len(encode_event(event)) < len(encode(snapshot_of(surface))) / 10


def test_every_field_of_a_snapshot_is_in_a_part() -> None:
    names = [name for fields in PARTS.values() for name in fields]
    assert sorted([*names, "strips"]) == sorted(field.name for field in dataclasses.fields(Snapshot))


def test_a_mixer_asks_for_the_stream_only_of_a_daemon_that_offers_it(surface: RecordingSurface) -> None:
    # a daemon from before the stream: whole snapshots, as always
    old = Follower()
    before = snapshot_of(surface, features=tuple(feature for feature in FEATURES if feature != "stream"))
    old_line = decode_message(encode(before))
    assert isinstance(old_line, Snapshot)
    assert old.take(old_line) is None
    assert old.take(old_line) is None
    assert old.snapshot == before
    # a daemon with it: asked once
    new = Follower()
    line = decode_message(encode(snapshot_of(surface)))
    assert isinstance(line, Snapshot)
    assert new.take(line) == StartStream()
    assert new.take(line) is None


def test_a_mixer_from_before_the_stream_skips_its_lines(surface: RecordingSurface) -> None:
    source = StreamSource(started=1)
    ((_key, event),) = source.update(snapshot_of(surface))
    line = json.loads(encode_event(event))
    # what a client before the stream checks first: the version of a snapshot
    assert line["version"] != json.loads(encode(snapshot_of(surface)))["version"]


def test_a_follower_out_of_step_asks_for_the_whole_state_again(surface: RecordingSurface) -> None:
    source = StreamSource(started=1)
    follower = Follower()
    ((_key, first),) = source.update(snapshot_of(surface))
    follower.take(through(first))
    surface.strips[0].set_text(0, "Mic")
    ((_key, change),) = source.update(snapshot_of(surface))
    follower.take(through(change))

    # the same event again, or one of another generation: it doesn't fit
    assert follower.take(through(change)) == StartStream()
    assert follower.take(through(dataclasses.replace(change, seq=99))) is None
    assert shown(follower.snapshot) == shown(snapshot_of(surface))
    follower.take(through(source.whole()))
    surface.strips[0].set_text(0, "Out")
    ((_key, later),) = source.update(snapshot_of(surface))
    follower.take(through(later))
    assert shown(follower.snapshot) == shown(snapshot_of(surface))
    assert follower.take(through(dataclasses.replace(later, generation="other", seq=later.seq + 1))) == StartStream()

    follower.reset()
    assert follower.snapshot is None


def test_a_queue_keeps_the_newest_event_of_each_part() -> None:
    queue = StreamQueue()
    queue.put(("strip", 1), b"strip 1\n")
    queue.put("meters", b"meters 1\n")
    queue.put(("strip", 1), b"strip 1 again\n")
    queue.put("meters", b"meters 2\n")
    queue.put(("part", "slots"), b"slots\n")

    # each after what it may change again: the meters come after the strip
    assert list(queue.pending.values()) == [b"strip 1 again\n", b"meters 2\n", b"slots\n"]
    queue.put("snapshot", b"snapshot\n")
    assert list(queue.pending.values()) == [b"snapshot\n"]


def test_a_strip_that_moves_only_its_meter_is_no_strip_event(surface: RecordingSurface) -> None:
    source = StreamSource(started=1)
    source.update(snapshot_of(surface))
    surface.send(protocol.fader(3, 4000))
    surface.strips[3].set_meter(5)

    kinds = [type(event).__name__ for _key, event in source.update(snapshot_of(surface))]

    assert kinds == ["StripChanged", "MetersChanged"]
    surface.strips[3].set_meter(6)
    assert [type(event).__name__ for _key, event in source.update(snapshot_of(surface))] == ["MetersChanged"]
