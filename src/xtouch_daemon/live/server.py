"""
The socket of the live view in the daemon: it sends the snapshots of the device to every client, takes the requests
of the clients of the same user, and sends the log to those that watch it.
"""

import asyncio
import contextlib
import dataclasses
import logging
import math
import os
import socket
import struct
import time
from collections.abc import Callable, Hashable
from dataclasses import dataclass, field
from pathlib import Path

from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Button, Color, Led
from xtouch_daemon.hardware.surface import Surface
from xtouch_daemon.live.codec import (
    decode_request,
    encode,
    encode_event,
    encode_known,
    encode_log,
    encode_reply,
    encode_twin,
)
from xtouch_daemon.live.log import LogBuffer
from xtouch_daemon.live.messages import (
    STREAM_VERSION,
    DaemonRequest,
    EndLog,
    Glide,
    KnownDevices,
    LogLines,
    LogRequest,
    Reply,
    Snapshot,
    StartStream,
    StripState,
    TwinView,
    VoipClient,
    VoipState,
    WatchLog,
)
from xtouch_daemon.live.stream import StreamSource
from xtouch_daemon.system.tasks import contained, spawn
from xtouch_daemon.voip.provider import VoipProvider

_LOGGER = logging.getLogger(__name__)


MAX_BUFFER = 768 * 1024
"""Bytes a client may lag behind (about 300 states, 5 s) before it is dropped."""
MAX_REQUEST = 1024 * 1024
"""
The longest line a client may send; a configuration has a few KB. A longer one ends the connection: the daemon reads
nothing without a limit.
"""


STALL = 5.0
"""
Seconds a client of the stream may stay behind (more than STREAM_BUFFER waits for it) before it is dropped. One that
reads nothing at all first fills the buffer of its socket in the kernel (some 200 KB, a minute of meters).
"""
STRIPS_INTERVAL = 0.1
"""
Seconds a snapshot for a change of the strips alone (a meter) waits after the last one: the meters of the device
change 40 times a second, the GUI draws them 10 times, and each snapshot costs a build and a line to every client.
"""
STREAM_BUFFER = 16 * 1024
"""Bytes that may wait for a client of the stream; beyond them its events wait in its `StreamQueue`."""


@dataclass
class StreamQueue:
    """
    What waits for a client of the stream while it reads what was sent before: a newer event of the same key replaces
    the older one (it tells all of it), and goes to the end, after what it may change again. So the queue stays short
    however slow the client is: a snapshot, a part each, a strip each, the meters.
    """

    pending: dict[Hashable, bytes] = field(default_factory=dict[Hashable, bytes])
    behind: bool = False
    """Whether the client is behind: what is queued waits until it caught up (see `LiveServer._pump()`)."""
    caught_up: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None

    def put(self, key: Hashable, line: bytes) -> None:
        if key == "snapshot":
            # the whole state: nothing before it matters any more
            self.pending.clear()
        self.pending.pop(key, None)
        self.pending[key] = line

    def take(self) -> list[bytes]:
        lines = list(self.pending.values())
        self.pending.clear()
        return lines


def _color_name(color: Color) -> str:
    return "off" if color == Color.BLACK else color.name.lower()


def strip_states(surface: Surface, now: float) -> tuple[StripState, ...]:
    """What the strips of the device show at `now` (`time.monotonic()`): the surface's mirror of it."""
    mirror = surface.mirror
    mirror.advance(now)
    states: list[StripState] = []
    for index, strip in enumerate(mirror.strips):
        position, mode, center = strip.ring
        top, bottom = mirror.text(index)
        # the strips of the test while it has the device
        motion = surface.front[index].glide
        glide: Glide | None = None
        if motion is not None and strip.known:
            # from the tick the live view was told last, which the motor follows: the GUI draws the rest of the way
            told, velocity, target, smooth, ease, ramp, at = motion
            fader: float | None = told / protocol.FADER_MAX
            glide = Glide(
                now if at is None else at,
                velocity / protocol.FADER_MAX,
                target / protocol.FADER_MAX,
                smooth=smooth,
                ease=ease,
                ramp=ramp,
            )
        elif strip.known:
            # where the motor goes: it gets there in a moment, without anything else to tell
            fader = round((strip.target if strip.moving and not strip.touched else strip.fader) / protocol.FADER_MAX, 4)
        else:
            fader = None
        states.append(
            StripState(
                color=_color_name(strip.color),
                text=(top.rstrip(), bottom.rstrip()),
                leds={button.name.lower(): _led_name(strip.leds[button]) for button in Button},
                ring=position,
                ring_mode=mode.name.lower(),
                fader=fader,
                # the surface's touch: on a fader without a working sensor a move is one
                touched=surface.front[index].touched,
                meter=strip.meter,
                # a dark meter has nothing to fall from: when it was set again does not matter
                meter_at=strip.meter_at if strip.meter else None,
                glide=glide,
                ring_center=center,
                # what the controllers of the strips say (the strips of the test have none of it)
                controls=dict(surface.strips[index].controls),
                name=surface.strips[index].named or None,
            )
        )
    return tuple(states)


def voip_state(provider: VoipProvider) -> VoipState:
    """The voice chat, for the live view."""
    return VoipState(
        provider=provider.name,
        connected=provider.connected,
        client=provider.client,
        channel=provider.channel,
        participants=len(provider.participants),
        names=tuple(participant.name for participant in provider.participants),
        ids=tuple(participant.id for participant in provider.participants),
        clients=tuple(VoipClient(client.name, client.channel) for client in provider.clients),
    )


def _led_name(led: Led) -> str:
    return led.name.lower()


def peer_uid(sock: socket.socket) -> int:
    """The user of the process at the other end of a Unix socket, as the kernel tells it (SO_PEERCRED)."""
    credentials = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    _pid, uid, _gid = struct.unpack("3i", credentials)
    return uid


type RequestHandler = Callable[[object, DaemonRequest], Reply | None]
"""Handles a request of a client (the object stands for it, see `LiveServer.tell()`), returns the answer if any."""


class LiveServer:
    """
    Serves the snapshots of `snapshot` on the Unix socket at `path`, for as long as `run()` runs: a new one whenever
    something changed (see `changed()`), not on a timer. What moves by itself (a meter that falls, a fader that
    glides) is told once, and the GUI draws it moving (see `StripState`). A client that asks for the stream
    (`StartStream`) gets only what changed (see `live.stream`); `strips` builds the strips alone, for a change of
    them only (`strips_changed()`). `on_request` handles
    the requests of clients of the user the daemon runs as (without it, requests are refused), `on_close` learns of
    every client whose connection ended. `log` has the records a client gets with `WatchLog` (without it, the request
    is refused).
    """

    def __init__(
        self,
        path: Path,
        snapshot: Callable[[], Snapshot],
        on_request: RequestHandler | None = None,
        on_close: Callable[[object], None] = lambda client: None,
        known: Callable[[], KnownDevices] = lambda: KnownDevices(()),
        log: LogBuffer | None = None,
        strips: Callable[[], tuple[StripState, ...]] | None = None,
    ):
        self.path = path
        self._snapshot = snapshot
        self._strips = strips
        self._on_request = on_request
        self._on_close = on_close
        self._known = known
        self.clients: set[asyncio.StreamWriter] = set()
        self._last: Snapshot | None = None
        """What the clients were sent last: the same snapshot again is not sent (a glide is told from its tick)."""
        self._due = False
        """Whether a snapshot goes out once the event loop is through with what it does now."""
        self._whole = True
        """Whether more than the strips may have changed since `_latest`: the next snapshot is built whole."""
        self._published_at = -math.inf
        """When the last snapshot was built (the time of the event loop), for STRIPS_INTERVAL."""
        self._strips_timer: asyncio.TimerHandle | None = None
        """The wait of a change of the strips for STRIPS_INTERVAL."""
        self._latest: Snapshot | None = None
        """The snapshot built last, for a change of the strips only."""
        self._streams: dict[asyncio.StreamWriter, StreamQueue] = {}
        """The clients of the stream, with what waits for each."""
        self._source = StreamSource(time.time_ns())
        self._log = log
        self._watchers: dict[asyncio.StreamWriter, int] = {}
        """The clients that watch the log, with the `seq` of the latest record each was sent."""
        self._log_due = False
        """Whether new records go out once the event loop gets to it."""
        self._loop: asyncio.AbstractEventLoop | None = None

    async def run(self) -> None:
        """Serves until cancelled. A socket that can't be made is logged: the daemon works without the live view."""
        try:
            # the user's own: $XDG_RUNTIME_DIR is, and so is the fallback directory (see `instance.runtime_file()`)
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # left behind by a daemon that was killed; registering the instance made sure that none runs
            self.path.unlink(missing_ok=True)
            server = await asyncio.start_unix_server(self._serve, self.path, limit=MAX_REQUEST)
            self.path.chmod(0o600)
        except OSError as e:
            _LOGGER.error(f"No live view for the GUI, can't serve {self.path}: {e}")
            return
        try:
            await asyncio.Event().wait()
        finally:
            server.close()
            for client in list(self.clients):
                self._end_stream(client)
                client.close()
            self.clients.clear()
            self._watchers.clear()
            self._unwatched()
            self.path.unlink(missing_ok=True)

    def tell(self, client: object, reply: Reply) -> None:
        """Sends a reply the client did not ask for, e.g. that its preview ended. Nothing for one that is gone."""
        if client in self.clients:
            assert isinstance(client, asyncio.StreamWriter)
            self._send(client, encode_reply(reply))

    def tell_view(self, client: object, view: TwinView) -> None:
        """Sends the view of the twin of `client` to it alone. Nothing for one that is gone."""
        if client in self.clients:
            assert isinstance(client, asyncio.StreamWriter)
            self._send(client, encode_twin(view))

    def publish_known(self) -> None:
        """The devices the daemon remembers changed: every client gets them."""
        line = encode_known(self._known())
        for client in list(self.clients):
            self._send(client, line)

    def changed(self) -> None:
        """
        Something the snapshot tells may have changed: the clients get the new one once the event loop is through
        with what it does now, so that what changes together goes out together. As often as things change, no less.
        """
        self._whole = True
        self._schedule()

    def strips_changed(self) -> None:
        """
        Only what the strips show changed (a meter): like `changed()`, and only the strips are built anew, at most
        every STRIPS_INTERVAL.
        """
        if self._strips is None:
            self._whole = True
        if not self.clients or self._due or self._strips_timer is not None:
            return
        loop = asyncio.get_running_loop()
        wait = self._published_at + STRIPS_INTERVAL - loop.time()
        if wait <= 0:
            self._schedule()
        else:
            self._strips_timer = loop.call_later(wait, self._strips_waited)

    def _strips_waited(self) -> None:
        self._strips_timer = None
        self._schedule()

    def _schedule(self) -> None:
        if not self.clients or self._due:
            return
        self._due = True
        asyncio.get_running_loop().call_soon(self._publish)

    def _publish(self) -> None:
        self._due = False
        if self._strips_timer is not None:
            # this snapshot has the strips too
            self._strips_timer.cancel()
            self._strips_timer = None
        if not self.clients:
            return
        self._published_at = asyncio.get_running_loop().time()
        if self._whole or self._latest is None or self._strips is None:
            snapshot = self._snapshot()
        else:
            snapshot = dataclasses.replace(self._latest, strips=self._strips())
        self._whole = False
        self._latest = snapshot
        if self._streams:
            self._stream(snapshot)
        plain = [client for client in self.clients if client not in self._streams]
        if not plain:
            # a client that comes gets the whole snapshot, and the next one after it
            self._last = None
            return
        if snapshot == self._last:
            return
        self._last = snapshot
        line = encode(snapshot)
        for client in plain:
            self._send(client, line)

    def _stream(self, snapshot: Snapshot) -> None:
        """What changed since the clients of the stream got the snapshot before: each event made once, for all."""
        for key, event in self._source.update(snapshot):
            line = encode_event(event)
            for queue in self._streams.values():
                queue.put(key, line)
        for client, queue in list(self._streams.items()):
            self._flush(client, queue)

    def _flush(self, client: asyncio.StreamWriter, queue: StreamQueue) -> None:
        """
        Writes what waits for the client at once, so it comes in order with the replies and views written meanwhile;
        unless it is behind: then `_pump()` writes it once it caught up.
        """
        if queue.behind or not queue.pending:
            return
        client.writelines(queue.take())
        if client.transport.get_write_buffer_size() > STREAM_BUFFER:
            queue.behind = True
            queue.caught_up.set()

    def _start_stream(self, client: asyncio.StreamWriter, request: StartStream) -> Reply | None:
        """The client gets the stream: the whole snapshot now, then the events (again from a snapshot if it streams)."""
        if request.version != STREAM_VERSION:
            # it reads whole snapshots on
            return Reply("error", False, f"The daemon streams version {STREAM_VERSION} only")
        # the clients of the stream catch up first, so that the snapshot is where they all are
        snapshot = self._snapshot()
        self._latest = snapshot
        self._stream(snapshot)
        queue = self._streams.get(client)
        if queue is None:
            queue = self._streams[client] = StreamQueue()
            client.transport.set_write_buffer_limits(high=STREAM_BUFFER)
            queue.task = spawn(self._pump(client, queue), "a client of the live view stream")
        queue.put("snapshot", encode_event(self._source.whole()))
        self._flush(client, queue)
        return None

    async def _pump(self, client: asyncio.StreamWriter, queue: StreamQueue) -> None:
        """
        While the client is behind, waits until it read what was written (at most STALL), then writes what waits for
        it, of which a newer event replaced what it changes meanwhile.
        """
        try:
            while True:
                await queue.caught_up.wait()
                queue.caught_up.clear()
                async with asyncio.timeout(STALL):
                    await client.drain()
                queue.behind = False
                self._flush(client, queue)
        except TimeoutError:
            self._drop(client)
        except ConnectionError:
            # it is gone: `_serve` ends the connection
            pass
        finally:
            if self._streams.get(client) is queue:
                self._end_stream(client)

    def _end_stream(self, client: asyncio.StreamWriter) -> None:
        queue = self._streams.pop(client, None)
        if queue is not None and queue.task is not None and queue.task is not asyncio.current_task():
            queue.task.cancel()

    def _send(self, client: asyncio.StreamWriter, line: bytes) -> None:
        if client.transport.get_write_buffer_size() > MAX_BUFFER:
            self._drop(client)
            return
        client.write(line)

    def _drop(self, client: asyncio.StreamWriter) -> None:
        """It does not read: dropped rather than waited for (it can connect again)."""
        self.clients.discard(client)
        self._unwatch(client)
        self._end_stream(client)
        # at once: closing would wait for it to read what is still queued
        client.transport.abort()
        _LOGGER.warning("Dropping a live view client that does not keep up")

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.clients.add(writer)
        # the whole state right away, not only once something changes
        self._latest = self._snapshot()
        self._send(writer, encode(self._latest))
        if (known := self._known()).devices:
            self._send(writer, encode_known(known))
        # the socket is 0600, but root can connect anyway
        trusted = peer_uid(writer.get_extra_info("socket")) == os.getuid()
        try:
            # until it closes the connection
            with contextlib.suppress(ConnectionError):
                while line := await reader.readline():
                    self._request(writer, line, trusted)
        except ValueError:
            # longer than MAX_REQUEST: where the next request starts is lost
            _LOGGER.warning(f"Dropping a live view client that sent more than {MAX_REQUEST} bytes in one line")
            self._send(writer, encode_reply(Reply("error", False, f"A request has at most {MAX_REQUEST} bytes")))
        finally:
            self.clients.discard(writer)
            self._unwatch(writer)
            self._end_stream(writer)
            self._on_close(writer)
            if writer.transport.get_write_buffer_size():
                # a client that does not read what is still queued would keep the connection, and the daemon from
                # ending, until it did
                writer.transport.abort()
            else:
                writer.close()
            with contextlib.suppress(ConnectionError):
                await writer.wait_closed()

    def _request(self, client: asyncio.StreamWriter, line: bytes, trusted: bool) -> None:
        refused = Reply("error", False, "The daemon takes requests only from the user it runs as")
        reply: Reply | None
        try:
            request = decode_request(line)
        except ValueError as e:
            reply = Reply("error", False, f"Can't read the request: {e}") if trusted else refused
        else:
            if isinstance(request, StartStream):
                # of anyone: the stream tells what every client gets
                reply = self._start_stream(client, request)
            elif not trusted:
                reply = refused
            elif isinstance(request, WatchLog | EndLog):
                reply = self._log_request(client, request)
            elif self._on_request is None:
                reply = refused
            else:
                reply = Reply("error", False, "The daemon failed on the request, see its log")
                with contained(f"the request {type(request).__name__} of the live view"):
                    reply = self._on_request(client, request)
        if reply is not None:
            self._send(client, encode_reply(reply))

    # -- the log ------------------------------------------------------------------------------------------------------

    def _log_request(self, client: asyncio.StreamWriter, request: LogRequest) -> Reply | None:
        if isinstance(request, EndLog):
            self._unwatch(client)
            return None
        if self._log is None:
            return Reply("error", False, "The daemon keeps no log")
        # what it kept, then every new record
        entries = self._log.since(0)
        self._watchers[client] = entries[-1].seq if entries else self._log.last
        self._send(client, encode_log(LogLines(entries, backlog=True)))
        self._loop = asyncio.get_running_loop()
        self._log.on_entry = self._logged
        return None

    def _logged(self) -> None:
        """A new record (in the thread that logged it): the watchers get it once the event loop gets to it."""
        if self._log_due:
            return
        self._log_due = True
        assert self._loop is not None, "set with the first watcher"
        self._loop.call_soon_threadsafe(self._publish_log)

    def _publish_log(self) -> None:
        self._log_due = False
        assert self._log is not None
        for client, seq in list(self._watchers.items()):
            entries = self._log.since(seq)
            if entries:
                self._watchers[client] = entries[-1].seq
                self._send(client, encode_log(LogLines(entries)))

    def _unwatch(self, client: asyncio.StreamWriter) -> None:
        self._watchers.pop(client, None)
        if not self._watchers:
            self._unwatched()

    def _unwatched(self) -> None:
        """Nobody watches the log: a record costs nothing more than its place in the buffer."""
        if self._log is not None:
            self._log.on_entry = None
