"""
The applications the mixer still shows after their streams went, as the daemon holds them (`slots.inputs.Lingering`):
a browser ends the stream of a paused video a few seconds after the pause, and the application should not leave the
section Playback for that. A held application keeps its row: its volume and Mute still work, and the mixer sets them
on the next stream of the application (WirePlumber restores the volume it had before; the mixer only sets what was
changed meanwhile, once). Without Qt and without a clock of its own: the backend gives the time.

The mixer keeps a row at least as long as the daemon keeps the application, and may keep it longer:

- While the daemon keeps the application (`live.messages.KeptApp`: a paused media player, the `hold` of its pool, a
  present channel), its row stays. Without a daemon that tells it, a paused media player (MPRIS) keeps it.
- Then, or right away (the stream ended and nothing keeps it), it stays `ENDED_HOLD` seconds more.
- A change of its volume or Mute starts its time again.
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from xtouch_daemon.audio.model import Stream
from xtouch_daemon.live.messages import KeptApp
from xtouch_daemon.slots.inputs import Lingering, app_matches

ENDED_HOLD = 10.0
"""Seconds an application keeps its row after its last stream ended and nothing keeps it (or after the daemon let it
go): long enough for the next track or a reload of the page."""


@dataclass(frozen=True)
class Held:
    """An application without a stream that the mixer still shows."""

    app: str
    stream: Stream
    """Its last stream, with the volume and Mute it gets next."""
    paused: bool
    """Its media player is paused (else its stream ended, or the daemon keeps it a while)."""
    since: float
    until: float
    """When its time started, and when its row goes (`math.inf` while a paused player or its channel keeps it)."""


@dataclass(frozen=True)
class Apply:
    """A volume and Mute set on a held application, for its new stream."""

    index: int
    volume: int | None
    muted: bool | None


class StreamHolds:
    """See the module. `update` takes the streams; `want` a change on a held application."""

    def __init__(self, ended: float = ENDED_HOLD) -> None:
        self._lingering = Lingering[str](ended)
        self._last: dict[str, Stream] = {}
        """The last stream of each application seen, with what was changed on it while held."""
        self._went: dict[str, float] = {}
        """When the last stream of an application went (or its row was touched since)."""
        self._wanted: dict[str, tuple[int | None, bool | None]] = {}
        """The volume and Mute changed on a held application, for its next stream."""
        self._paused: frozenset[str] = frozenset()
        self._daemon: Mapping[str, KeptApp] | None = None
        """What the daemon keeps, by application; None without a daemon that tells it."""
        self._there: tuple[str, ...] = ()
        self.held: tuple[Held, ...] = ()

    def _keeps(self, app: str) -> bool:
        """Whether something keeps the application: the daemon, or without one its paused player."""
        if self._daemon is not None:
            return app in self._daemon
        return self._is_paused(app)

    def _is_paused(self, app: str) -> bool:
        if self._daemon is not None:
            return (kept := self._daemon.get(app)) is not None and kept.paused
        stream = self._last.get(app)
        names = tuple(self._paused)
        binary = stream.binary if stream is not None else ""
        return app_matches(app, names) or (bool(binary) and app_matches(binary, names))

    def _kept_too(self) -> tuple[str, ...]:
        """
        The applications with a stream, and those something keeps: as if they were there, so that the time of an ended
        stream starts when nothing keeps them any more.
        """
        kept = (app for app in self._last if app not in self._there and self._keeps(app))
        return (*self._there, *kept)

    def update(
        self,
        streams: Iterable[Stream],
        paused: frozenset[str],
        now: float,
        daemon: Iterable[KeptApp] | None = None,
    ) -> list[Apply]:
        """
        Takes the streams that play (or are paused), the names of the paused media players and their processes, and
        what the daemon keeps (None without a daemon that tells it). Returns what to set on the new streams of
        applications that were changed while held.
        """
        self._paused = frozenset(name.lower() for name in paused)
        self._daemon = None if daemon is None else {kept.app: kept for kept in daemon}
        there: dict[str, Stream] = {}
        for stream in streams:
            if stream.app not in there or (stream.playing and not there[stream.app].playing):
                there[stream.app] = stream
        applies: list[Apply] = []
        for app, stream in there.items():
            self._went.pop(app, None)
            if app in self._wanted:
                volume, muted = self._wanted.pop(app)
                applies.append(Apply(stream.index, volume, muted))
            self._last[app] = stream
        for app in self._last:
            if app not in there:
                self._went.setdefault(app, now)
        self._there = tuple(there)
        names = self._lingering.update(self._kept_too(), now)
        for app in list(self._last):
            if app not in names:
                self._last.pop(app)
                self._went.pop(app, None)
                self._wanted.pop(app, None)
        self.held = tuple(self._held(app, now) for app in names if app not in there)
        return applies

    def _held(self, app: str, now: float) -> Held:
        went = self._went.get(app, now)
        ending = self._lingering.ending(app)
        paused = self._is_paused(app)
        if ending is None:
            # kept: as long as that lasts, then the time of an ended stream
            kept = self._daemon.get(app) if self._daemon is not None else None
            last = kept.until if kept is not None and kept.until is not None else math.inf
            since, until = went, last + self._lingering.after
        else:
            since, until = ending
        return Held(app, replace(self._last[app], corked=True), paused, since, until)

    def want(self, app: str, now: float, volume: int | None = None, muted: bool | None = None) -> bool:
        """A volume or Mute set on a held application: its next stream gets it, and its time starts again."""
        if app not in self._last or app in self._there:
            return False
        old_volume, old_muted = self._wanted.get(app, (None, None))
        self._wanted[app] = (old_volume if volume is None else volume, old_muted if muted is None else muted)
        last = self._last[app]
        self._last[app] = replace(
            last, volume=last.volume if volume is None else volume, muted=last.muted if muted is None else muted
        )
        # the time starts again: as if it had been there just now
        self._went[app] = now
        self._lingering.update((*self._kept_too(), app), now)
        self._lingering.update(self._kept_too(), now)
        self.held = tuple(self._held(held.app, now) for held in self.held)
        return True

    def deadline(self) -> float | None:
        """
        When the next held row goes, None without one. A row something keeps waits for a change of that (a new
        message of the daemon, a player that plays), not for a time.
        """
        return min((held.until for held in self.held if self._lingering.ending(held.app) is not None), default=None)


def hide_text(seconds: float) -> str:
    """The time left of a held row: `8 s` under a minute, else `4:12`."""
    left = max(0, math.ceil(seconds))
    if left < 60:
        return f"{left} s"
    return f"{left // 60}:{left % 60:02d}"


def hold_timer(held: Held, now: float) -> dict[str, float | str]:
    """
    What the row of a held application shows of its time: the share left (`share`, 1 when it started), the milliseconds
    left (`ms`, over which its badge drains), the badge (`text`, e.g. `Ended · 8 s`) and its tooltip (`tip`). A row a
    paused player keeps has no time: its badge stays full.
    """
    if held.until == math.inf:
        why = "Its media player is paused" if held.paused else "The control surface keeps it"
        return {
            "share": 1.0,
            "ms": 0.0,
            "text": "Paused" if held.paused else "Kept",
            "tip": f"{why}: the row stays as long. A volume or Mute set here goes to its next sound.",
        }
    span = held.until - held.since
    left = max(0.0, held.until - now)
    share = min(1.0, left / span) if span > 0 else 0.0
    reason = "Paused" if held.paused else "Ended"
    why = "Its media player is paused" if held.paused else "Its sound ended"
    return {
        "share": share,
        "ms": left * 1000,
        "text": f"{reason} · {hide_text(left)}",
        "tip": f"{why}: the row hides in {hide_text(left)}. A volume or Mute set here goes to its next sound.",
    }
