"""
Telling the running daemon what to do with a channel, over the socket of its live view (`live.Act`): for a click in a
bar, a hotkey or a script. See docs/development/design/actions.md.
"""

import time
from collections.abc import Iterator
from dataclasses import asdict
from typing import Any, get_args

import click

from xtouch_daemon.audio.boost import decibels_text
from xtouch_daemon.cli.modes import _connect, _live_lines
from xtouch_daemon.cli.options import JSON_OPTION, echo_json
from xtouch_daemon.config.loudness import Profile
from xtouch_daemon.live.codec import encode_request
from xtouch_daemon.live.messages import Act, ChannelView, Reply, Snapshot, TwinView

PROFILES: tuple[Profile, ...] = get_args(Profile)
"""The profiles of even loudness."""
WAIT = 15.0
"""Seconds `--wait` waits for a switch (a card that switches profile takes a few)."""


class Refused(click.ClickException):
    """The daemon said no: no such channel or choice, the choice is not there, ... (exit code 1)."""


class NoneThere(click.ClickException):
    """None of the choices to step through is there (exit code 3)."""

    exit_code = 3


class NoDaemon(click.ClickException):
    """No daemon runs, or it did not answer (exit code 4)."""

    exit_code = 4


class TooOld(click.ClickException):
    """The daemon is older than this program and doesn't take actions (exit code 5)."""

    exit_code = 5


def _channel_option(only: str | None) -> list[str] | None:
    return None if only is None else [each.strip() for each in only.split(",") if each.strip()]


class _Daemon:
    """A connection to the live view of the daemon that takes actions."""

    def __init__(self) -> None:
        try:
            self.sock = _connect()
        except click.ClickException as e:
            raise NoDaemon(e.message) from e
        self.lines = self.sock.makefile("rb")
        self.messages: Iterator[Snapshot | Reply | TwinView] = _live_lines(self.lines)
        try:
            self.snapshot = self._next_snapshot()
            if "act" not in self.snapshot.features:
                raise TooOld("the daemon is older than this program, restart it")
        except click.ClickException:
            self.__exit__()
            raise

    def __enter__(self) -> _Daemon:
        return self

    def __exit__(self, *_: object) -> None:
        self.lines.close()
        self.sock.close()

    def _next_snapshot(self) -> Snapshot:
        try:
            return next(message for message in self.messages if isinstance(message, Snapshot))
        except (StopIteration, TimeoutError) as e:
            raise NoDaemon("the daemon did not answer") from e

    def channel(self, name: str) -> ChannelView:
        view = next((view for view in self.snapshot.channels if view.id == name), None)
        if view is None:
            names = ", ".join(view.id for view in self.snapshot.channels) or "none"
            raise Refused(f"There is no channel {name} ({names})")
        return view

    def act(self, request: Act) -> Reply:
        self.sock.sendall(encode_request(request))
        try:
            reply = next(message for message in self.messages if isinstance(message, Reply))
        except (StopIteration, TimeoutError) as e:
            raise NoDaemon("the daemon did not answer") from e
        if not reply.ok:
            raise (NoneThere if reply.code == "none_there" else Refused)(reply.message)
        return reply

    def wait(self, name: str, choice: str) -> None:
        """Until the choice of the channel is `choice`, with no switch on its way."""
        deadline = time.monotonic() + WAIT
        while True:
            view = next((view for view in self.snapshot.channels if view.id == name), None)
            if view is not None and view.choice == choice and not view.choosing:
                return
            left = deadline - time.monotonic()
            if left <= 0:
                raise Refused(f"{name}: the switch to {choice} did not finish within {WAIT:.0f} seconds")
            self.sock.settimeout(left)
            try:
                self.snapshot = next(message for message in self.messages if isinstance(message, Snapshot))
            except StopIteration as e:
                raise NoDaemon("the daemon closed the connection") from e
            except TimeoutError:
                continue


def _level(view: ChannelView) -> str:
    """`40%`, `40% muted`, or nothing while idle."""
    if view.volume is None:
        return ""
    return f"{view.volume}%{' muted' if view.muted else ''}"


def _loudness(view: ChannelView) -> str:
    """`loudness music`, `loudness off`, or nothing without even loudness."""
    if view.loudness is None:
        return ""
    return f"loudness {view.loudness_profile if view.loudness else 'off'}"


def _choice_lines(view: ChannelView) -> list[str]:
    """`*` the choice, ` ` one that is there, `-` one that is not."""
    marks = {
        choice: "*" if choice == view.choice else " " if choice in view.available else "-" for choice in view.choices
    }
    return [f"{marks[choice]} {choice}" for choice in view.choices]


class _ChannelGroup(click.Group):
    """`channel CHANNEL --json` too: the options of the group may follow the channel when no command does."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        if not any(arg in self.commands for arg in args[1:2]):
            args = [arg for arg in args if arg.startswith("-")] + [arg for arg in args if not arg.startswith("-")]
        return super().parse_args(ctx, args)


@click.group(cls=_ChannelGroup, invoke_without_command=True)
@click.argument("name", metavar="CHANNEL", required=False)
@JSON_OPTION
@click.pass_context
def channel(ctx: click.Context, name: str | None, as_json: bool) -> None:
    """
    The channels of the running daemon, or one CHANNEL with its volume, even loudness and choices (`*` chosen, `-`
    not there); a command tells the daemon what to do with it, as the device does. Exit codes: 1 refused, 3 none of
    the choices is there, 4 no daemon, 5 the daemon is too old.
    """
    ctx.obj = name
    if ctx.invoked_subcommand is not None:
        return
    with _Daemon() as daemon:
        if name is None:
            views = daemon.snapshot.channels
            if as_json:
                echo_json({"channels": [asdict(view) for view in views]})
                return
            rows = [(view.id, view.choice or "", _level(view), _loudness(view)) for view in views]
            # the columns some channel has, each as wide as its widest
            widths = [max(len(row[column]) for row in rows) for column in range(4)] if rows else []
            for row in rows:
                cells = [f"{cell:<{width}}" for cell, width in zip(row, widths, strict=True) if width]
                click.echo("  ".join(cells).rstrip())
            return
        view = daemon.channel(name)
        if as_json:
            echo_json(asdict(view))
            return
        if view.volume is not None:
            click.echo(f"Volume: {_level(view)}")
        if view.loudness is not None:
            click.echo(f"Even loudness: {'on, ' + str(view.loudness_profile) if view.loudness else 'off'}")
        if view.boost is not None:
            click.echo(f"Boost: {decibels_text(view.boost)}")
        if not view.choices and view.volume is None and view.loudness is None:
            click.echo(f"{name} has no choices")
        for line in _choice_lines(view):
            click.echo(line)


@channel.command()
@click.argument("choice", required=False)
@click.option("--next", "step", flag_value=1, type=int, help="The next choice that is there.")
@click.option("--previous", "step", flag_value=-1, type=int, help="The choice before that is there.")
@click.option(
    "--only",
    metavar="A,B",
    help="Steps through these choices only, in the order of the file; from another one, back to the one of them "
    "chosen last.",
)
@click.option("--toggle", metavar="A,B", help="Short for `--next --only A,B`.")
@click.option("--wait", is_flag=True, help=f"Returns once the switch is done (at most {WAIT:.0f} seconds).")
@JSON_OPTION
@click.pass_obj
def choose(
    name: str | None,
    choice: str | None,
    step: int | None,
    only: str | None,
    toggle: str | None,
    wait: bool,
    as_json: bool,
) -> None:
    """
    Switches CHANNEL to CHOICE (its label, or #N from 1), or to the next or previous one: as Select does, with the
    profile of the card first, without pausing the media of browsers. Returns when the switch starts.
    """
    if name is None:
        raise click.UsageError("Name the channel: xtouch-daemon channel CHANNEL choose ...")
    if toggle is not None:
        if only is not None or step is not None:
            raise click.UsageError("--toggle goes alone: it is --next --only")
        step, only = 1, toggle
    if (choice is None) == (step is None):
        raise click.UsageError("Give a CHOICE, or --next, --previous or --toggle")
    if only is not None and step is None:
        raise click.UsageError("--only goes with --next or --previous")
    args: dict[str, Any] = {"choice": choice} if choice is not None else {"step": step}
    if (subset := _channel_option(only)) is not None:
        args["only"] = subset
    with _Daemon() as daemon:
        reply = daemon.act(Act(f"channel:{name}", "choose", args))
        data = reply.data or {}
        if wait and isinstance(chosen := data.get("choice"), str):
            daemon.wait(name, chosen)
    if as_json:
        echo_json(data)
    else:
        click.echo(reply.message)


def _act(name: str | None, action: str, args: dict[str, Any], as_json: bool) -> None:
    """Sends the action on the channel and prints the reply: its message, or its data as JSON."""
    if name is None:
        raise click.UsageError(f"Name the channel: xtouch-daemon channel CHANNEL {action.replace('_', '-')} ...")
    with _Daemon() as daemon:
        reply = daemon.act(Act(f"channel:{name}", action, args))
    if as_json:
        echo_json(reply.data or {})
    else:
        click.echo(reply.message)


@channel.command(context_settings={"ignore_unknown_options": True})
@click.argument("value", metavar="N|+N|-N")
@JSON_OPTION
@click.pass_obj
def volume(name: str | None, value: str, as_json: bool) -> None:
    """
    Sets the volume of CHANNEL to N percent, or raises (+N) or lowers (-N) it, within the range of its fader. The
    fader follows, as for the encoder.
    """
    try:
        number = int(value)
    except ValueError as e:
        raise click.UsageError(f"{value} is no volume: N, +N or -N, in whole percent") from e
    relative = value.startswith(("+", "-"))
    _act(name, "volume", {"delta": number} if relative else {"volume": number}, as_json)


SWITCH = click.Choice(["on", "off", "toggle"])


def _switch_args(key: str, value: str) -> dict[str, Any]:
    return {"toggle": True} if value == "toggle" else {key: value == "on"}


@channel.command()
@click.argument("value", metavar="[on|off|toggle]", type=SWITCH, default="toggle")
@JSON_OPTION
@click.pass_obj
def mute(name: str | None, value: str, as_json: bool) -> None:
    """Mutes CHANNEL (on), unmutes it (off), or toggles it, as Mute does."""
    _act(name, "mute", _switch_args("muted", value), as_json)


@channel.command()
@click.argument("value", metavar="[on|off|toggle]", type=SWITCH, default="toggle")
@JSON_OPTION
@click.pass_obj
def loudness(name: str | None, value: str, as_json: bool) -> None:
    """Switches the even loudness of CHANNEL on, off, or toggles it, as the button `loudness` does."""
    _act(name, "loudness", _switch_args("on", value), as_json)


@channel.command("loudness-profile")
@click.argument("profile", required=False, type=click.Choice(PROFILES))
@click.option("--next", "step", is_flag=True, help="The next profile, as the button `loudness_profile` does.")
@JSON_OPTION
@click.pass_obj
def loudness_profile(name: str | None, profile: str | None, step: bool, as_json: bool) -> None:
    """Gives the even loudness of CHANNEL the PROFILE, or the next one; the LCD names it."""
    if (profile is None) == (not step):
        raise click.UsageError("Give a PROFILE, or --next")
    _act(name, "loudness_profile", {"step": 1} if step else {"profile": profile}, as_json)
