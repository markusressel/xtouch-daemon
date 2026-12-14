import asyncio
import dataclasses
import json
import os
import socket
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from tests.support.hardware import RecordingSurface
from tests.support.tasks import finish_tasks
from tests.support.waiting import until
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware import surface as surface_module
from xtouch_daemon.hardware.protocol import Button, Color, Led, RingMode
from xtouch_daemon.live import codec
from xtouch_daemon.live import server as server_module
from xtouch_daemon.live.codec import (
    decode,
    decode_message,
    decode_request,
    encode,
    encode_known,
    encode_reply,
    encode_request,
    encode_twin,
)
from xtouch_daemon.live.messages import (
    FEATURES,
    ButtonView,
    ChannelView,
    EndPreview,
    EndTest,
    HoldReason,
    HoldView,
    KeepPreview,
    KeepTest,
    KnownDevice,
    KnownDevices,
    MetersChanged,
    MqttState,
    Pending,
    Play,
    Reply,
    Request,
    SetMode,
    SetOverride,
    SlotsState,
    SlotView,
    Snapshot,
    StartPreview,
    StartStream,
    StartTest,
    StateView,
    StreamSnapshot,
    StripChanged,
    StripState,
    TwinView,
    meter_now,
)
from xtouch_daemon.live.server import MAX_BUFFER, LiveServer, strip_states
from xtouch_daemon.live.stream import Follower
from xtouch_daemon.simulator.device import METER_FALL
from xtouch_daemon.slots.outcomes import Situation


@pytest.fixture(autouse=True)
async def no_tasks_left() -> AsyncIterator[None]:
    yield
    await finish_tasks()


def snapshot_of(surface: RecordingSurface, config: str = "abc") -> Snapshot:
    return Snapshot(config, device=True, sound_server=False, mqtt=None, strips=strip_states(surface, 0.0))


async def serve(server: LiveServer) -> asyncio.Task[None]:
    task = asyncio.create_task(server.run())
    for _ in range(100):
        if server.path.exists():
            # a moment without clients
            await asyncio.sleep(0.02)
            return task
        await asyncio.sleep(0.005)
    raise AssertionError("the server did not start")


def test_a_strip_is_described_as_the_device_shows_it(surface: RecordingSurface, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(surface_module.time, "monotonic", lambda: 100.0)
    strip = surface.strips[2]
    strip.set_color(Color.CYAN)
    strip.set_text(0, "Speaker")
    strip.set_text(1, "46%")
    strip.set_led(Button.MUTE, Led.ON)
    strip.set_led(Button.SELECT, Led.FLASH)
    strip.set_ring(7, RingMode.WRAP)
    surface.send(protocol.fader(2, 8191))
    strip.set_meter(10)
    monkeypatch.undo()

    states = strip_states(surface, 100.0 + 2 * METER_FALL + 0.01)

    assert states[2] == StripState(
        color="cyan",
        text=("Speaker", "46%"),
        leds={"rec": "off", "solo": "off", "mute": "on", "select": "flash"},
        ring=7,
        ring_mode="wrap",
        fader=0.5,
        touched=False,
        meter=10,
        meter_at=100.0,
        controls={},
    )
    # the GUI lets the meter fall from there, to 0 and not below
    assert meter_now(states[2], 100.0 + 2 * METER_FALL + 0.01) == 8
    assert meter_now(states[2], 1000.0) == 0
    # nothing known yet: dark, and no fader position
    assert states[0].color == "off"
    assert states[0].fader is None


def test_a_strip_tells_what_its_controls_do(surface: RecordingSurface):
    surface.strips[1].set_controls({"fader": "The volume of Spotify.", "mute": "Mutes Spotify."}, "Spotify")
    surface.strips[1].set_claimed({"select": "Toggles the state night."})

    states = strip_states(surface, 0.0)

    assert states[1].controls == {
        "fader": "The volume of Spotify.",
        "mute": "Mutes Spotify.",
        "select": "Toggles the state night.",
    }
    assert states[0].controls == {}
    # and the name in them, for the GUI to color
    assert (states[0].name, states[1].name) == (None, "Spotify")
    snapshot = snapshot_of(surface)
    assert decode(encode(snapshot)) == snapshot
    # of a daemon that does not tell them
    older = encode(snapshot).replace(b',"controls":{}', b"")
    assert b'"controls":{}' not in older
    # (before 0.3.0): None, so the GUI doesn't say that they do nothing
    assert decode(older).strips[0].controls is None  # type: ignore[union-attr]


async def test_a_change_of_what_the_controls_do_is_sent(surface: RecordingSurface, socket_dir: Path):
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)
    first = decode(await reader.readline())
    assert isinstance(first, Snapshot)
    assert first.strips[0].controls == {}

    surface.strips[0].set_controls({"fader": "The volume of Spotify."})

    line = await asyncio.wait_for(reader.readline(), 5)
    changed = decode(line)
    assert isinstance(changed, Snapshot)
    assert changed.strips[0].controls == {"fader": "The volume of Spotify."}
    writer.close()
    await writer.wait_closed()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


def test_a_snapshot_goes_through_a_line(surface: RecordingSurface):
    surface.strips[0].set_text(0, "Mic")
    snapshot = snapshot_of(surface)
    line = encode(snapshot)

    assert line.endswith(b"\n")
    assert line.count(b"\n") == 1
    assert decode(line) == snapshot
    assert decode(b'{"version": 0}') is None
    # with the connection to the broker
    state = MqttState("broker:1883", "me", connected=False, ready=False, error="Not authorized", entities=3)
    with_mqtt = Snapshot("abc", True, False, False, snapshot.strips, state)
    assert decode(encode(with_mqtt)) == with_mqtt
    # with its version
    versioned = Snapshot("abc", True, False, None, snapshot.strips, daemon_version="1.2.3")
    assert decode(encode(versioned)) == versioned
    # the device plugged in while the daemon drives the virtual one
    plugged = Snapshot("abc", True, False, None, snapshot.strips, virtual=True, device_plugged=True)
    assert decode(encode(plugged)) == plugged
    # with slots
    slots = SlotsState(
        "gaming",
        None,
        (SlotView(1, 0, "out", None, None, ("shows out",)), SlotView(2, 1, None, "auto", "app:Spotify", ())),
        (
            StateView(
                "call", True, False, "2026-11-17T10:00:00+00:00", "mumble runs", "auto", ((1.0, False), (2.0, True))
            ),
        ),
        {"auto": ("app:mpv",)},
    )
    with_slots = Snapshot("abc", True, False, None, snapshot.strips, slots=slots)
    assert decode(encode(with_slots)) == with_slots
    # with what holds each slot and the timers; an older daemon tells none
    hold = HoldView("chat", True, (HoldReason("window", "telegram"),), Pending(False, 1.25, 13.5))
    held = SlotsState(
        "gaming",
        None,
        (SlotView(1, 0, "chat", None, None, (), hold, "app:Spotify"),),
        (StateView("call", False, False, None, None, "auto", (), Pending(True, 1.5, 4.5)),),
        {},
        holds=(hold, HoldView("app:Spotify", True, (HoldReason("hold", "Spotify"),))),
    )
    with_holds = Snapshot("abc", True, False, None, snapshot.strips, slots=held)
    assert decode(encode(with_holds)) == with_holds
    raw = json.loads(encode(with_holds))
    for key in ("hold", "then"):
        del raw["slots"]["slots"][0][key]
    del raw["slots"]["states"][0]["pending"]
    del raw["slots"]["holds"]
    plain = decode(json.dumps(raw).encode())
    assert isinstance(plain, Snapshot)
    assert plain.slots is not None
    assert plain.slots.slots[0].hold is None
    assert plain.slots.slots[0].then is None
    # with reality as a situation, where Simulate starts
    now = Situation("gaming", frozenset({"call", "night"}), frozenset({"voip"}), people=2, apps=1, devices=0)
    with_now = Snapshot("abc", True, False, None, snapshot.strips, slots=dataclasses.replace(slots, now=now))
    assert decode(encode(with_now)) == with_now
    assert b'"on":["call","night"]' in encode(with_now)
    with pytest.raises(TypeError, match="object is not JSON"):
        codec._sets(object())  # pyright: ignore[reportPrivateUsage]
    # with the channels that have sound; an older daemon tells none
    sounding = Snapshot("abc", True, False, None, snapshot.strips, sounding=("out", "game"))
    assert decode(encode(sounding)) == sounding
    assert decode(encode(sounding).replace(b',"sounding":["out","game"]', b"")) == dataclasses.replace(
        sounding, sounding=()
    )
    # a custom channel with its value, meter and buttons; a client before them reads the rest
    screen = ChannelView(
        "screen",
        kind="custom",
        value=0.7,
        value_min=0.3,
        value_text="70%",
        value_format="{value:.0%}",
        level=0.7,
        description="Brightness of the left screen",
        buttons=(ButtonView("mute", "x", label="Black"),),
    )
    with_custom = Snapshot("abc", True, False, None, snapshot.strips, channels=(screen,))
    assert decode(encode(with_custom)) == with_custom
    # the streams the daemon hides, for the mixer; an older daemon tells none: the filter chains
    virtual = Snapshot("abc", True, False, None, snapshot.strips, hide_streams="virtual")
    assert decode(encode(virtual)) == virtual
    assert decode(encode(virtual).replace(b',"hide_streams":"virtual"', b"")) == dataclasses.replace(
        virtual, hide_streams="filters"
    )
    with pytest.raises(ValueError, match="Expecting value"):
        decode(b"garbage")


async def test_a_client_gets_the_state_at_once_and_then_every_change(surface: RecordingSurface, socket_dir: Path):
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    assert server.path.stat().st_mode & 0o777 == 0o600

    reader, writer = await asyncio.open_unix_connection(server.path)
    first = decode(await reader.readline())
    assert first is not None
    assert first.strips[0].text == ("", "")

    surface.strips[0].set_text(0, "Mic")
    second = decode(await asyncio.wait_for(reader.readline(), 1))
    assert second is not None
    assert second.strips[0].text == ("Mic", "")

    # told again what it shows already: nothing is sent
    surface.send(protocol.lcd_text(0, 0, "Mic"))
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(reader.readline(), 0.1)

    writer.write(b"ignored\n")
    writer.close()
    await writer.wait_closed()
    for _ in range(100):
        if not server.clients:
            break
        await asyncio.sleep(0.005)
    assert server.clients == set()

    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert not server.path.exists()


async def test_a_client_that_does_not_read_is_dropped(
    surface: RecordingSurface, socket_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)
    await reader.readline()
    for _ in range(100):
        if server.clients:
            break
        await asyncio.sleep(0.005)
    (client,) = server.clients
    monkeypatch.setattr(client.transport, "get_write_buffer_size", lambda: MAX_BUFFER + 1)

    surface.strips[0].set_text(0, "Mic")
    # the server closes the connection instead of sending more
    assert await asyncio.wait_for(reader.read(), 1) == b""

    assert server.clients == set()
    assert "Dropping a live view client that does not keep up" in caplog.text
    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_clients_are_closed_when_the_server_stops(surface: RecordingSurface, socket_dir: Path):
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)
    await reader.readline()

    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert await asyncio.wait_for(reader.read(), 1) == b""
    writer.close()


async def test_a_client_that_does_not_read_keeps_neither_the_server_nor_the_daemon_from_ending(
    surface: RecordingSurface, socket_dir: Path
):
    # e.g. the GUI, frozen while it waits for `systemctl stop`: the daemon ends all the same
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    task = await serve(server)
    frozen = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    frozen.connect(str(server.path))
    for _ in range(100):
        if server.clients:
            break
        await asyncio.sleep(0.005)
    (client,) = server.clients
    # more than the socket takes: the rest waits in the server for a read that never comes
    client.write(b"x" * 10_000_000)
    assert client.transport.get_write_buffer_size() > 0
    serving = [
        other for other in asyncio.all_tasks() if getattr(other.get_coro(), "__qualname__", "") == "LiveServer._serve"
    ]
    assert len(serving) == 1

    # the server stops, then the end of the daemon (`asyncio.run()`) cancels what is left and waits for it
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    for other in serving:
        other.cancel()
    _, pending = await asyncio.wait(serving, timeout=1)
    frozen.close()
    assert not pending


# -- requests -------------------------------------------------------------------------------------------------------


def test_requests_and_replies_go_through_a_line(surface: RecordingSurface):
    for request in (
        StartPreview('[channel.x]\ntype = "empty"\n'),
        KeepPreview(),
        EndPreview(),
        SetMode("gaming"),
        SetOverride("call", "on"),
        StartPreview(
            "[slots]\n",
            Situation("gaming", frozenset({"call"}), frozenset({"mic"}), people=2, apps=1, devices=3),
            on_device=False,
        ),
        Play(protocol.ButtonPressed(2, Button.MUTE, True), preview=True),
        Play(protocol.FaderTouched(1, False)),
    ):
        line = encode_request(request)
        assert line.count(b"\n") == 1
        assert decode_request(line) == request
    with pytest.raises(ValueError, match="not JSON"):
        decode_request(b"garbage")
    with pytest.raises(ValueError, match="unknown"):
        decode_request(b'{"request": "reboot"}')
    with pytest.raises(ValueError, match="unknown"):
        decode_request(b'{"request": "preview", "config": 1}')
    with pytest.raises(ValueError, match="unknown"):
        decode_request(b'{"request": "layout", "layout": "gaming"}')

    reply = Reply("preview", False, "strip[1].type: wrong")
    assert decode_message(encode_reply(reply)) == reply

    # a GUI that knows no replies ignores them like lines of another version
    assert decode(encode_reply(reply)) is None
    assert b'"version"' not in encode_reply(reply)
    # the snapshot of a daemon that previews
    snapshot = dataclasses.replace(snapshot_of(surface), preview=True, features=FEATURES)
    assert decode_message(encode(snapshot)) == snapshot


@pytest.mark.parametrize(
    "event",
    [
        protocol.FaderMoved(0, 8191),
        protocol.FaderTouched(1, True),
        protocol.ButtonPressed(2, Button.SELECT, False),
        protocol.EncoderTurned(3, -2),
        protocol.EncoderPressed(7, True),
    ],
)
def test_every_event_a_hand_plays_goes_through_a_line(event: protocol.StripEvent):
    assert decode_request(encode_request(Play(event))) == Play(event)


def test_the_devices_the_daemon_remembers_go_through_a_line_and_are_no_snapshot():
    known = KnownDevices((KnownDevice("buds", "Buds", "output", None, None, 1.5, 40, True),))
    line = encode_known(known)
    assert line.count(b"\n") == 1
    assert decode_message(line) == known
    assert decode(line) is None
    # the devices themselves have the fields a client from before the volumes knows; a daemon from then sends none
    data = json.loads(line)
    assert "volume" not in data["known_devices"][0]
    del data["volumes"]
    assert decode_message(json.dumps(data).encode()) == KnownDevices(
        (KnownDevice("buds", "Buds", "output", None, None, 1.5),)
    )


@pytest.mark.parametrize("request_", [StartTest(), KeepTest(), EndTest()])
def test_the_requests_of_the_test_go_through_a_line(request_: StartTest | KeepTest | EndTest):
    assert decode_request(encode_request(request_)) == request_


def test_the_view_of_a_twin_goes_through_a_line_and_is_no_snapshot():
    state = StripState(
        color="cyan",
        text=("Out", "50%"),
        leds={"rec": "off", "solo": "off", "mute": "on", "select": "flash"},
        ring=3,
        ring_mode="dot",
        fader=0.5,
        touched=False,
        meter=2,
    )
    view = TwinView("abc", (state,), SlotsState("default", None, (), (), {}))
    line = encode_twin(view)
    assert line.count(b"\n") == 1
    assert decode_message(line) == view
    assert decode(line) is None


class Requests:
    """What the daemon would do with the requests: recorded, and answered."""

    def __init__(self) -> None:
        self.received: list[tuple[object, Request]] = []
        self.closed: list[object] = []

    def handle(self, client: object, request: Request) -> Reply | None:
        self.received.append((client, request))
        return Reply("preview", True) if isinstance(request, StartPreview) else None


async def replies(reader: asyncio.StreamReader, count: int = 1) -> list[Reply]:
    """The next `count` replies, past the snapshots."""
    result: list[Reply] = []
    while len(result) < count:
        message = decode_message(await asyncio.wait_for(reader.readline(), 1))
        if isinstance(message, Reply):
            result.append(message)
    return result


async def test_requests_of_the_user_are_handled_and_answered(surface: RecordingSurface, socket_dir: Path):
    requests = Requests()
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface), requests.handle, requests.closed.append)
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)

    writer.write(encode_request(StartPreview("text")) + encode_request(KeepPreview()) + b"nonsense\n")
    assert await replies(reader, 2) == [
        Reply("preview", True),
        Reply("error", False, "Can't read the request: not JSON (Expecting value: line 1 column 1 (char 0))"),
    ]
    (client,) = server.clients
    assert requests.received == [(client, StartPreview("text")), (client, KeepPreview())]

    # news it did not ask for
    server.tell(client, Reply("ended", True, "the GUI ended it"))
    assert await replies(reader) == [Reply("ended", True, "the GUI ended it")]

    writer.close()
    await writer.wait_closed()
    await until(lambda: requests.closed)
    assert requests.closed == [client]
    # it is gone: nothing to tell
    server.tell(client, Reply("ended", True, "late"))
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_requests_of_other_users_are_refused(
    surface: RecordingSurface, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    requests = Requests()
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface), requests.handle)
    task = await serve(server)
    # e.g. root, who can connect to a socket of mode 0600
    monkeypatch.setattr(server_module, "peer_uid", lambda sock: os.getuid() + 1)
    reader, writer = await asyncio.open_unix_connection(server.path)
    # it still sees what the device shows
    assert decode(await reader.readline()) is not None

    writer.write(encode_request(StartPreview("text")))

    assert await replies(reader) == [Reply("error", False, "The daemon takes requests only from the user it runs as")]
    assert requests.received == []
    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_without_a_handler_requests_are_refused(surface: RecordingSurface, socket_dir: Path):
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)

    writer.write(encode_request(EndPreview()))

    assert (await replies(reader))[0].kind == "error"
    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_a_client_of_the_stream_gets_changes_and_one_from_before_whole_snapshots(
    surface: RecordingSurface, socket_dir: Path
) -> None:
    built: list[str] = []

    def snapshot() -> Snapshot:
        built.append("whole")
        return dataclasses.replace(snapshot_of(surface), features=FEATURES)

    def strips() -> tuple[StripState, ...]:
        built.append("strips")
        return strip_states(surface, 0.0)

    server = LiveServer(socket_dir / "live.sock", snapshot, strips=strips)
    surface.on_change = server.changed
    surface.on_meter = server.strips_changed
    task = await serve(server)
    old_reader, old_writer = await asyncio.open_unix_connection(server.path)
    reader, writer = await asyncio.open_unix_connection(server.path)
    follower = Follower()
    for stream in (old_reader, reader):
        first = decode_message(await stream.readline())
        assert isinstance(first, Snapshot)
    assert follower.take(first) == StartStream()
    writer.write(encode_request(StartStream()))
    start = decode_message(await reader.readline())
    assert isinstance(start, StreamSnapshot)
    follower.take(start)

    surface.strips[0].set_text(0, "Mic")
    change = decode_message(await asyncio.wait_for(reader.readline(), 1))
    assert isinstance(change, StripChanged)
    assert change.index == 0
    follower.take(change)
    old = decode_message(await asyncio.wait_for(old_reader.readline(), 1))
    assert isinstance(old, Snapshot)
    assert old.strips[0].text == ("Mic", "")
    # a meter: only the strips are built
    built.clear()
    surface.strips[1].set_meter(7)
    meters = decode_message(await asyncio.wait_for(reader.readline(), 1))
    assert isinstance(meters, MetersChanged)
    follower.take(meters)
    assert built == ["strips"]
    old = decode_message(await asyncio.wait_for(old_reader.readline(), 1))
    assert isinstance(old, Snapshot)
    assert follower.snapshot == old

    for stream in (writer, old_writer):
        stream.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_a_client_of_the_stream_that_does_not_read_is_dropped(
    surface: RecordingSurface, socket_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)
    await reader.readline()
    await until(lambda: bool(server.clients))
    (client,) = server.clients

    async def stuck() -> None:
        await asyncio.Event().wait()

    # it read nothing of what the server wrote: the next snapshot waits until it did
    monkeypatch.setattr(client, "drain", stuck)
    monkeypatch.setattr(client.transport, "get_write_buffer_size", lambda: server_module.STREAM_BUFFER + 1)
    loop = asyncio.get_running_loop()
    start = loop.time()
    writer.write(encode_request(StartStream()))
    # the server closes the connection after STALL
    await reader.readline()
    assert await asyncio.wait_for(reader.read(), 10) == b""

    assert loop.time() - start == server_module.STALL
    assert server.clients == set()
    assert "Dropping a live view client that does not keep up" in caplog.text
    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def connect_stream(server: LiveServer) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """A client of the stream, past its snapshot."""
    reader, writer = await asyncio.open_unix_connection(server.path)
    await reader.readline()
    writer.write(encode_request(StartStream()))
    assert isinstance(decode_message(await reader.readline()), StreamSnapshot)
    return reader, writer


async def test_a_client_that_asks_for_another_version_of_the_stream_keeps_whole_snapshots(
    surface: RecordingSurface, socket_dir: Path
) -> None:
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)
    await reader.readline()

    writer.write(encode_request(StartStream(version=4)))
    reply = decode_message(await reader.readline())
    assert isinstance(reply, Reply)
    assert not reply.ok
    surface.strips[0].set_text(0, "Mic")
    assert isinstance(decode_message(await asyncio.wait_for(reader.readline(), 1)), Snapshot)

    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_the_events_of_the_stream_go_out_before_what_is_told_after_them(
    surface: RecordingSurface, socket_dir: Path
) -> None:
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await connect_stream(server)
    (client,) = server.clients

    surface.strips[0].set_text(0, "Mic")
    asyncio.get_running_loop().call_soon(server.tell, client, Reply("ended", True, "the preview ended"))

    assert isinstance(decode_message(await asyncio.wait_for(reader.readline(), 1)), StripChanged)
    assert isinstance(decode_message(await asyncio.wait_for(reader.readline(), 1)), Reply)
    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_the_events_for_a_client_that_is_behind_wait_and_the_newest_replace_them(
    surface: RecordingSurface, socket_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = LiveServer(socket_dir / "live.sock", lambda: snapshot_of(surface))
    surface.on_change = server.changed
    task = await serve(server)
    reader, writer = await connect_stream(server)
    (client,) = server.clients
    waiting = [server_module.STREAM_BUFFER + 1]
    read = asyncio.Event()

    async def drain() -> None:
        await read.wait()
        waiting[0] = 0

    monkeypatch.setattr(client, "drain", drain)
    monkeypatch.setattr(client.transport, "get_write_buffer_size", lambda: waiting[0])
    surface.strips[0].set_text(0, "A")
    assert isinstance(decode_message(await asyncio.wait_for(reader.readline(), 1)), StripChanged)

    # behind: the next ones wait, and the newest of the strip replaces the one before
    for text in ("B", "C"):
        surface.strips[0].set_text(0, text)
        await asyncio.sleep(0.1)
    read.set()

    change = decode_message(await asyncio.wait_for(reader.readline(), 1))
    assert isinstance(change, StripChanged)
    assert change.strip.text[0] == "C"
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(reader.readline(), 0.1)
    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


async def test_meters_alone_go_out_at_most_every_strips_interval(surface: RecordingSurface, socket_dir: Path) -> None:
    server = LiveServer(
        socket_dir / "live.sock", lambda: snapshot_of(surface), strips=lambda: strip_states(surface, 0.0)
    )
    surface.on_meter = server.strips_changed
    task = await serve(server)
    reader, writer = await asyncio.open_unix_connection(server.path)
    await reader.readline()
    loop = asyncio.get_running_loop()

    surface.strips[0].set_meter(3)
    first = decode_message(await asyncio.wait_for(reader.readline(), 1))
    sent = loop.time()
    # the device's meters change 40 times a second: the next snapshot waits, and has the newest level
    surface.strips[0].set_meter(5)
    surface.strips[0].set_meter(7)
    second = decode_message(await asyncio.wait_for(reader.readline(), 1))
    assert isinstance(first, Snapshot)
    assert isinstance(second, Snapshot)
    assert loop.time() - sent == pytest.approx(server_module.STRIPS_INTERVAL)
    assert (first.strips[0].meter, second.strips[0].meter) == (3, 7)

    writer.close()
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
