"""
The stream of the live view (`StartStream`): instead of the whole snapshot at every change, a client gets it once and
then only what changed, the state of one strip, the meters, or one part of the snapshot (`PARTS`). `StreamSource`
works out those events in the daemon, `Follower` puts them together again in a client.
"""

import dataclasses
import itertools
from collections.abc import Hashable

from xtouch_daemon.live.messages import (
    PARTS,
    MetersChanged,
    PartChanged,
    Snapshot,
    StartStream,
    StreamEvent,
    StreamSnapshot,
    StripChanged,
    StripState,
    steady_glide,
)

type Meters = tuple[tuple[int, float | None], ...]


def meters(strips: tuple[StripState, ...]) -> Meters:
    """The level of the meter of each strip and when it was set, as a `MetersChanged` has them."""
    return tuple((strip.meter, strip.meter_at) for strip in strips)


_KEPT = tuple(
    field.name for field in dataclasses.fields(StripState) if field.name not in ("fader", "glide", "meter", "meter_at")
)
"""The fields of a strip that `_strip_key()` takes as they are."""


def _strip_key(state: StripState) -> tuple[object, ...]:
    """
    What a `StripChanged` tells of a strip that `steady()` keeps: not where its glide is, not its meter (a
    `MetersChanged` tells that). A tuple, not a copy of the strip: the meters change it 80 times a second.
    """
    glide = state.glide
    motion = (state.fader, None) if glide is None else (None, steady_glide(glide))
    return (*motion, *(getattr(state, name) for name in _KEPT))


class StreamSource:
    """
    What the clients of a stream have, and the events that bring them to a new snapshot (`update()`). One for all
    clients: each event is made once. `started` (e.g. `time.time_ns()`) makes the generations of this daemon unique.
    """

    def __init__(self, started: int) -> None:
        self._prefix = f"{started}-"
        self._generations = itertools.count(1)
        self.generation = ""
        self.seq = 0
        self.snapshot: Snapshot | None = None
        """The snapshot the clients have, None before the first."""
        self._strips: tuple[tuple[object, ...], ...] = ()
        self._meters: Meters = ()
        self._parts: dict[str, tuple[object, ...]] = {}

    def whole(self) -> StreamSnapshot:
        """The snapshot the clients have, for a client that starts. Only after the first `update()`."""
        assert self.snapshot is not None, "only after the first update"
        return StreamSnapshot(self.generation, self.seq, self.snapshot)

    def update(self, snapshot: Snapshot) -> list[tuple[Hashable, StreamEvent]]:
        """
        The events from the snapshot the clients have to `snapshot`, each with its key: a newer event of the same key
        tells all an older one does (see `LiveServer`). A new configuration starts a new generation with the whole
        snapshot.
        """
        before = self.snapshot
        if before is None or snapshot.config != before.config or len(snapshot.strips) != len(before.strips):
            self.generation = f"{self._prefix}{next(self._generations)}"
            self._take(snapshot)
            return [("snapshot", self.whole())]
        events: list[tuple[Hashable, StreamEvent]] = []
        keys = tuple(_strip_key(state) for state in snapshot.strips)
        for index, (key, state) in enumerate(zip(keys, snapshot.strips, strict=True)):
            if key != self._strips[index]:
                events.append((("strip", index), StripChanged(self.generation, self._next(), index, state)))
        levels = meters(snapshot.strips)
        if levels != self._meters:
            events.append(("meters", MetersChanged(self.generation, self._next(), levels)))
        for part, names in PARTS.items():
            values = tuple(getattr(snapshot, name) for name in names)
            if values != self._parts[part]:
                fields = dict(zip(names, values, strict=True))
                events.append((("part", part), PartChanged(self.generation, self._next(), part, fields)))
        self._take(snapshot, keys)
        return events

    def _next(self) -> int:
        self.seq += 1
        return self.seq

    def _take(self, snapshot: Snapshot, keys: tuple[tuple[object, ...], ...] | None = None) -> None:
        self.snapshot = snapshot
        self._strips = keys if keys is not None else tuple(_strip_key(state) for state in snapshot.strips)
        self._meters = meters(snapshot.strips)
        self._parts = {part: tuple(getattr(snapshot, name) for name in names) for part, names in PARTS.items()}


class Follower:
    """
    A client's side: the latest snapshot of the daemon (`snapshot`), from its whole snapshots or from a stream. It asks
    for the stream (`take()` returns the request) once a daemon offers it (the feature `stream`); a daemon from
    before gets no request and sends whole snapshots as always.
    """

    def __init__(self) -> None:
        self.snapshot: Snapshot | None = None
        self._asked = False
        self._following = False
        """Whether the events apply: after a `StreamSnapshot`, until one doesn't fit."""
        self._generation = ""
        self._seq = 0

    def reset(self) -> None:
        """The connection ended: a new one starts with a whole snapshot."""
        self.snapshot = None
        self._asked = self._following = False
        self._generation, self._seq = "", 0

    def take(self, message: Snapshot | StreamEvent) -> StartStream | None:
        """Takes a line of the daemon into `snapshot`; returns a request to send it, if any."""
        match message:
            case Snapshot():
                self.snapshot = message
                if not self._asked and "stream" in message.features:
                    self._asked = True
                    return StartStream()
            case StreamSnapshot():
                self.snapshot = message.snapshot
                self._generation, self._seq = message.generation, message.seq
                self._following = True
            case _ if self._following and self._fits(message):
                self._seq = message.seq
                self.snapshot = self._applied(message)
            case _ if self._following:
                # out of step (can't happen on one connection, unless a daemon is wrong): the whole state again
                self._following = False
                return StartStream()
        return None

    def _fits(self, event: StreamEvent) -> bool:
        if event.generation != self._generation or event.seq <= self._seq or self.snapshot is None:
            return False
        return not isinstance(event, StripChanged) or 0 <= event.index < len(self.snapshot.strips)

    def _applied(self, event: StreamEvent) -> Snapshot:
        snapshot = self.snapshot
        assert snapshot is not None, "checked by _fits"
        match event:
            case StripChanged():
                strips = list(snapshot.strips)
                strips[event.index] = event.strip
                return dataclasses.replace(snapshot, strips=tuple(strips))
            case MetersChanged():
                strips = tuple(
                    dataclasses.replace(strip, meter=level, meter_at=at)
                    for strip, (level, at) in zip(snapshot.strips, event.meters, strict=False)
                )
                return dataclasses.replace(snapshot, strips=strips + snapshot.strips[len(strips) :])
            case PartChanged():
                return dataclasses.replace(snapshot, **event.fields)
            case StreamSnapshot():
                return event.snapshot
