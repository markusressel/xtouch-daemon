"""
Asking the running daemon over the socket of its live view: what the control surface shows now (`status`), picking
the mode (`mode`), sleep (`sleep`), and why a slot or channel shows what it does (`why`).
"""

import socket
import textwrap
import time
from collections.abc import Iterator
from pathlib import Path
from typing import BinaryIO, Literal, cast

import click

from xtouch_daemon.cli.options import JSON_OPTION, echo_json
from xtouch_daemon.hardware import protocol
from xtouch_daemon.live.codec import decode_message, encode_request
from xtouch_daemon.live.messages import (
    DaemonRequest,
    Reload,
    Reply,
    ReplyKind,
    SetMode,
    SetSleep,
    SlotsState,
    Snapshot,
    StripState,
    TwinView,
    fader_now,
    meter_now,
    text_hash,
)
from xtouch_daemon.slots.why import member_name, waiting_text, where
from xtouch_daemon.slots.why import why as explain
from xtouch_daemon.system import instance

TIMEOUT = 3.0
"""Seconds `mode` waits for the daemon."""


def _live_lines(lines: BinaryIO) -> Iterator[Snapshot | Reply | TwinView]:
    """The snapshots, replies and twin views of the live view, until the daemon closes the connection."""
    for line in lines:
        message = decode_message(line)
        # the devices the daemon remembers, its log and its stream are for the GUI
        if isinstance(message, Snapshot | Reply | TwinView):
            yield message


def _snapshot(messages: Iterator[Snapshot | Reply | TwinView]) -> Snapshot:
    """The first snapshot of the daemon."""
    try:
        return next(message for message in messages if isinstance(message, Snapshot))
    except (StopIteration, TimeoutError) as e:
        raise click.ClickException("the daemon did not answer") from e


def _slots(messages: Iterator[Snapshot | Reply | TwinView]) -> SlotsState:
    """The slots of the first snapshot of the daemon."""
    slots = _snapshot(messages).slots
    if slots is None:
        raise click.ClickException("the daemon is older than this program, restart it")
    return slots


def _connect() -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(TIMEOUT)
    try:
        sock.connect(str(instance.socket_file()))
    except OSError as e:
        sock.close()
        raise click.ClickException(f"the daemon does not run, or is older than this program ({e.strerror})") from e
    return sock


@click.command()
@click.argument("name", required=False)
@click.option("--next", "step", flag_value="+1", help="Switch to the next mode.")
@click.option("--previous", "step", flag_value="-1", help="Switch to the previous mode.")
@JSON_OPTION
def mode(name: str | None, step: str | None, as_json: bool) -> None:
    """
    List the modes of the running daemon, or pick the mode NAME (or the next or previous one); `auto` lets the
    rules decide again.
    """
    with _connect() as sock, sock.makefile("rb") as lines:
        messages = _live_lines(lines)
        slots = _slots(messages)
        if name is None and step is None:
            modes = ("default", *(state.name for state in slots.states if state.mode))
            if as_json:
                echo_json({"mode": slots.mode, "by_hand": slots.mode_pick is not None, "modes": modes})
                return
            for each in modes:
                click.echo(f"{'*' if each == slots.mode else ' '} {each}")
            click.echo("picked by hand" if slots.mode_pick is not None else "picked by the rules")
            return
        sock.sendall(encode_request(SetMode(name or step or "")))
        try:
            reply = next(message for message in messages if isinstance(message, Reply))
        except (StopIteration, TimeoutError) as e:
            raise click.ClickException("the daemon did not pick the mode") from e
        if not reply.ok:
            raise click.ClickException(reply.message)
        if as_json:
            echo_json({"mode": reply.message})
        else:
            click.echo(f"Mode {reply.message}")


def _ask(feature: ReplyKind, request: DaemonRequest | None, timeout: float = TIMEOUT) -> tuple[Snapshot, Reply | None]:
    """
    The first snapshot of the daemon, and its reply of kind `feature` to `request` (None: none asked). NoDaemon if no
    daemon runs or answers, TooOld if it doesn't take `feature`.
    """
    try:
        sock = _connect()
    except click.ClickException as e:
        raise NoDaemon(e.message) from e
    with sock, sock.makefile("rb") as lines:
        messages = _live_lines(lines)
        try:
            snapshot = _snapshot(messages)
        except click.ClickException as e:
            raise NoDaemon(e.message) from e
        if feature not in snapshot.features:
            raise TooOld("the daemon is older than this program, restart it")
        if request is None:
            return snapshot, None
        sock.settimeout(timeout)
        sock.sendall(encode_request(request))
        try:
            return snapshot, next(
                message for message in messages if isinstance(message, Reply) and message.kind == feature
            )
        except (StopIteration, TimeoutError) as e:
            raise NoDaemon("the daemon did not answer") from e


RELOAD_TIMEOUT = 30.0
"""Seconds `reload` waits for the daemon to load the file (a new voice chat or Home Assistant takes a moment)."""


@click.command("reload")
@JSON_OPTION
def reload(as_json: bool) -> None:
    """
    Load the configuration file into the running daemon now, and tell whether the daemon runs it. Exit codes: 1 the
    file has errors (the daemon runs the configuration before), 4 no daemon runs, 5 the daemon is older.
    """
    _, reply = _ask("reload", Reload(), RELOAD_TIMEOUT)
    assert reply is not None
    file = str((reply.data or {}).get("file", ""))
    if as_json:
        echo_json(
            {
                "file": file,
                "running": reply.ok,
                "loaded": reply.message == "loaded",
                "error": None if reply.ok else reply.message,
            }
        )
        if not reply.ok:
            raise SystemExit(1)
    elif reply.ok:
        click.echo(f"{file}: {'loaded' if reply.message == 'loaded' else 'running already, unchanged'}")
    else:
        raise click.ClickException(f"{file} has errors, the daemon runs the configuration before:\n{reply.message}")


SLEEP_STATES = {"on": True, "off": False, "toggle": None}


@click.command("sleep")
@click.argument("state", type=click.Choice(tuple(SLEEP_STATES)), required=False)
@JSON_OPTION
def sleep(state: str | None, as_json: bool) -> None:
    """
    Put the control surface to sleep (`on`): its LCDs and lights go off, the faders stay where they are. `off`
    wakes it, `toggle` does the other one; without STATE, tell whether it sleeps. Exit codes: 4 no daemon runs, 5
    the daemon is older.
    """
    snapshot, reply = _ask("sleep", None if state is None else SetSleep(SLEEP_STATES[state]))
    if reply is not None and not reply.ok:
        raise click.ClickException(reply.message)
    asleep = snapshot.asleep if reply is None else reply.message == "on"
    if as_json:
        echo_json({"asleep": asleep})
    else:
        click.echo(f"Sleep: {'on' if asleep else 'off'}")


class NoDaemon(click.ClickException):
    """No daemon runs, or it did not answer (exit code 4)."""

    exit_code = 4


class TooOld(click.ClickException):
    """The daemon is older than this program and doesn't take the request (exit code 5)."""

    exit_code = 5


@click.command()
@click.argument("target")
@JSON_OPTION
def why(target: str, as_json: bool) -> None:
    """
    Why the running daemon shows on slot TARGET (a number, 1 for the leftmost one) what it shows, or why the
    channel TARGET (its id) is where it is.
    """
    with _connect() as sock, sock.makefile("rb") as lines:
        slots = _slots(_live_lines(lines))
    if not as_json:
        click.echo(explain(slots, target))
    elif not target.isdigit():
        hold = next((hold for hold in slots.holds if hold.subject == target), None)
        echo_json({"channel": target, "where": where(slots, target), "hold": hold})
    elif (view := next((view for view in slots.slots if view.slot == int(target)), None)) is not None:
        echo_json(view)
    else:
        raise click.ClickException(f"Slot {target}: the daemon tells nothing about it")


def strip_now(strip: StripState, now: float) -> dict[str, object]:
    """What a strip shows at `now` (`time.monotonic()`): the moving parts where they are then."""
    fader = fader_now(strip, now)
    return {
        "lcd": list(strip.text),
        "color": strip.color,
        "leds": strip.leds,
        "fader": None if fader is None else round(fader, 3),
        "touched": strip.touched,
        "meter": meter_now(strip, now),
        "ring": strip.ring,
        "ring_mode": strip.ring_mode,
        "controls": strip.controls,
    }


def status_data(snapshot: Snapshot, now: float) -> dict[str, object]:
    """`status --json`: the connections, the mode and states, and per strip its slot and what it shows."""
    slots = snapshot.slots
    views = {view.slot: view for view in slots.slots} if slots is not None else {}
    strips: list[dict[str, object]] = []
    for number, strip in enumerate(snapshot.strips, start=1):
        view = views.get(number)
        shows = None
        if view is not None:
            shows = {"channel": view.channel, "pool": view.pool, "member": view.member}
        strips.append({"strip": number, "slot": shows, **strip_now(strip, now)})
    return {
        "daemon_version": snapshot.daemon_version,
        "control_surface": snapshot.device,
        "virtual": snapshot.virtual,
        "sound_server": snapshot.sound_server,
        "mqtt": snapshot.mqtt,
        "homeassistant": None if snapshot.homeassistant is None else snapshot.homeassistant.connected,
        "voip": None if snapshot.voip is None else snapshot.voip.connected,
        "showing": _showing(snapshot),
        "asleep": snapshot.asleep,
        "config": config_state(snapshot),
        "mode": None if slots is None else slots.mode,
        "mode_by_hand": None if slots is None else slots.mode_pick is not None,
        "states_on": {} if slots is None else {state.name: state.source for state in slots.states if state.value},
        "waiting": {} if slots is None else slots.waiting,
        "strips": strips,
    }


ConfigState = Literal["running", "changed", "rejected", "last_good", "unknown"]


def config_state(snapshot: Snapshot) -> dict[str, object]:
    """
    The configuration file against what the daemon runs: `running` (it runs the file as it is), `changed` (the file
    changed and the daemon has not loaded it yet), `rejected` (the daemon loaded it and runs the configuration
    before, `error` says why), `last_good` (it started with a file that had errors and runs the last good
    configuration), `unknown` (an older daemon).
    """
    path = snapshot.config_file
    state: ConfigState
    if path is None:
        state = "unknown"
    else:
        try:
            now = text_hash(Path(path).read_text(encoding="utf-8"))
        except OSError:
            now = None
        if now is not None and now == snapshot.file_rejected:
            state = "last_good" if snapshot.last_good else "rejected"
        elif now == snapshot.file_taken:
            state = "running"
        else:
            state = "changed"
    error = snapshot.file_error if state in ("rejected", "last_good") else None
    return {"file": path, "state": state, "error": error}


_CONFIG_TEXT: dict[ConfigState, str] = {
    "running": "running",
    "changed": "changed, not loaded yet (the daemon loads it within seconds, or: xtouch-daemon reload)",
    "rejected": "has errors, the daemon runs the configuration before",
    "last_good": "has errors, the daemon runs the last good configuration",
    "unknown": "unknown",
}


def _connections(snapshot: Snapshot) -> str:
    """`control surface connected, sound server connected, MQTT not connected`: the ones the daemon has."""
    connections = {
        "virtual control surface" if snapshot.virtual else "control surface": snapshot.device,
        "sound server": snapshot.sound_server,
        "MQTT": snapshot.mqtt,
        "Home Assistant": None if snapshot.homeassistant is None else snapshot.homeassistant.connected,
        "voice chat": None if snapshot.voip is None else snapshot.voip.connected,
    }
    return ", ".join(
        f"{name} {'connected' if up else 'not connected'}" for name, up in connections.items() if up is not None
    )


def _showing(snapshot: Snapshot) -> str:
    """What the strips show: the slots of the configuration, or something of the GUI."""
    if snapshot.test:
        return "test"
    if snapshot.simulated:
        return "simulation"
    return "preview" if snapshot.preview else "configuration"


_SHOWING = {
    "test": "The control surface runs its test, not the slots.",
    "simulation": "The control surface shows a situation of Simulate in the GUI.",
    "preview": "The control surface shows a configuration that the GUI previews, not the file.",
}


def _strip_text(strip: StripState, now: float) -> str:
    """`'Phones' / '46%', cyan, fader 46 %, meter 9/14, ring 4/11, LEDs: select`."""
    top, bottom = strip.text
    fader = fader_now(strip, now)
    lit = [led if how == "on" else f"{led} {how}" for led, how in strip.leds.items() if how != "off"]
    return ", ".join(
        [
            f"{top!r} / {bottom!r}",
            strip.color,
            "fader unknown" if fader is None else f"fader {round(fader * 100)} %",
            f"meter {meter_now(strip, now)}/{protocol.METER_MAX}",
            f"ring {strip.ring}/{protocol.RING_MAX}",
            f"LEDs: {', '.join(lit) or 'off'}",
        ]
    )


@click.command()
@JSON_OPTION
def status(as_json: bool) -> None:
    """
    What the running daemon shows on each strip of the control surface now (the LCD, its color, the fader, the meter,
    the ring, the LEDs), which slot shows what there, and what each control does. Also its connections, the mode
    and the states that are on.
    """
    with _connect() as sock, sock.makefile("rb") as lines:
        snapshot = _snapshot(_live_lines(lines))
    now = time.monotonic()
    if as_json:
        echo_json(status_data(snapshot, now))
        return
    version = f" {snapshot.daemon_version}" if snapshot.daemon_version else ""
    click.echo(f"Daemon{version}: {_connections(snapshot)}")
    config = config_state(snapshot)
    if config["file"] is not None:
        # an older daemon doesn't tell its file
        click.echo(f"Configuration: {config['file']}: {_CONFIG_TEXT[cast('ConfigState', config['state'])]}")
    if config["error"]:
        click.echo(textwrap.indent(str(config["error"]), "    "))
    slots = snapshot.slots
    if slots is not None:
        click.echo(f"Mode: {slots.mode} ({'picked by hand' if slots.mode_pick else 'picked by the rules'})")
        on = [f"{state.name} ({state.source})" if state.source else state.name for state in slots.states if state.value]
        click.echo(f"States on: {', '.join(on) or 'none'}")
    if note := _SHOWING.get(_showing(snapshot)):
        click.echo(note)
    if snapshot.asleep:
        click.echo("The control surface sleeps: its strips are dark (xtouch-daemon sleep off wakes it).")
    views = {view.slot: view for view in slots.slots} if slots is not None else {}
    for number, strip in enumerate(snapshot.strips, start=1):
        view = views.get(number)
        shows = f": {where_shown(view.channel, view.pool, view.member)}" if view is not None else ""
        click.echo(f"Strip {number}{shows}")
        click.echo(f"    {_strip_text(strip, now)}")
        for control, what in (strip.controls or {}).items():
            click.echo(f"    {control}: {what}")
    for pool, members in (slots.waiting if slots is not None else {}).items():
        click.echo(waiting_text(pool, members))


def where_shown(channel: str | None, pool: str | None, member: str | None) -> str:
    """What a slot shows, as `why` writes it: `out`, `auto:Spotify`, `people (none left, dark)`."""
    if pool is None:
        return channel or "nothing"
    return f"{pool}:{member_name(member)}" if member is not None else f"{pool} (none left, dark)"
