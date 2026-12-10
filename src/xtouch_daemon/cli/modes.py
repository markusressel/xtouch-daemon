"""
Asking the running daemon over the socket of its live view: what the control surface shows now (`status`), picking
the mode (`mode`), and why a slot or channel shows what it does (`why`).
"""

import socket
import time
from collections.abc import Iterator
from typing import BinaryIO

import click

from xtouch_daemon.cli.options import JSON_OPTION, echo_json
from xtouch_daemon.hardware import protocol
from xtouch_daemon.live.codec import decode_message, encode_request
from xtouch_daemon.live.messages import (
    KnownDevices,
    LogLines,
    Reply,
    SetMode,
    SlotsState,
    Snapshot,
    StripState,
    TwinView,
    fader_now,
    meter_now,
)
from xtouch_daemon.slots.why import member_name, where
from xtouch_daemon.slots.why import why as explain
from xtouch_daemon.system import instance

TIMEOUT = 3.0
"""Seconds `mode` waits for the daemon."""


def _live_lines(lines: BinaryIO) -> Iterator[Snapshot | Reply | TwinView]:
    """The snapshots, replies and twin views of the live view, until the daemon closes the connection."""
    for line in lines:
        message = decode_message(line)
        # the devices the daemon remembers and its log are for the GUI
        if message is not None and not isinstance(message, KnownDevices | LogLines):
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
        "mode": None if slots is None else slots.mode,
        "mode_by_hand": None if slots is None else slots.mode_pick is not None,
        "states_on": {} if slots is None else {state.name: state.source for state in slots.states if state.value},
        "waiting": {} if slots is None else slots.waiting,
        "strips": strips,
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
    slots = snapshot.slots
    if slots is not None:
        click.echo(f"Mode: {slots.mode} ({'picked by hand' if slots.mode_pick else 'picked by the rules'})")
        on = [f"{state.name} ({state.source})" if state.source else state.name for state in slots.states if state.value]
        click.echo(f"States on: {', '.join(on) or 'none'}")
    if note := _SHOWING.get(_showing(snapshot)):
        click.echo(note)
    views = {view.slot: view for view in slots.slots} if slots is not None else {}
    for number, strip in enumerate(snapshot.strips, start=1):
        view = views.get(number)
        shows = f": {where_shown(view.channel, view.pool, view.member)}" if view is not None else ""
        click.echo(f"Strip {number}{shows}")
        click.echo(f"    {_strip_text(strip, now)}")
        for control, what in (strip.controls or {}).items():
            click.echo(f"    {control}: {what}")
    for pool, members in (slots.waiting if slots is not None else {}).items():
        click.echo(f"Waiting for a slot of {pool}: {', '.join(members)}")


def where_shown(channel: str | None, pool: str | None, member: str | None) -> str:
    """What a slot shows, as `why` writes it: `out`, `auto:Spotify`, `people (none left, dark)`."""
    if pool is None:
        return channel or "nothing"
    return f"{pool}:{member_name(member)}" if member is not None else f"{pool} (none left, dark)"
