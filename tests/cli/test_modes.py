"""
`mode` and `why`, and what `check-config` says about what Select launches.
"""

import contextlib
import dataclasses
import json
import socket
import threading
from pathlib import Path

from click.testing import CliRunner

from tests.support.cli import invoke
from tests.support.strips import strips_of
from xtouch_daemon import cli
from xtouch_daemon.cli.configuration import describe_strip
from xtouch_daemon.cli.modes import config_state
from xtouch_daemon.live.codec import decode_request, encode, encode_reply
from xtouch_daemon.live.messages import (
    Reload,
    Reply,
    Request,
    SetMode,
    SetSleep,
    SlotsState,
    SlotView,
    Snapshot,
    StateView,
    StripState,
    text_hash,
)


def test_check_config_shows_what_select_launches() -> None:
    (apps, auto) = strips_of(
        '[channel.s1]\ntype = "apps"\nmatch = ["mumble"]\nlabel = "VoIP"\n'
        'launch = ["mumble", "mumble://me@example.org/Gaming Night"]\n'
        '[channel.s2]\ntype = "auto"\nlaunch = "spotify"\nlaunch_when_running = true\n'
    )
    assert describe_strip(apps, "voip") == (
        "'VoIP' applications mumble, select launches mumble 'mumble://me@example.org/Gaming Night' while it does "
        "not run (white, rec: recording, solo: off, encoder: media)"
    )
    assert "the next application that plays, select launches spotify also while it runs (" in describe_strip(auto, "a")
    (output, empty, other) = strips_of(
        '[channel.s1]\ntype = "output"\nmeter_point = "post_fader"\n[channel.s2]\ntype = "empty"\n'
        '[channel.s3]\ntype = "voip"\nperson = "Ann"\nlabel = "Mum"\n'
    )
    assert describe_strip(output, "out", "post_fader") == (
        "the default output (white, meter post-fader, rec: recording, solo: off, encoder: balance)"
    )
    assert describe_strip(empty, "x") == "empty"
    assert describe_strip(other, "ann") == "'Mum' Ann in the voice chat, dark while away (white, talking: green)"


SLOTS = SlotsState(
    "default",
    None,
    (),
    (StateView("gaming", False, True, None, None, "auto"), StateView("call", False, False, None, None, "auto")),
    {},
)


class FakeModes:
    """A daemon with channels, states and slots on a socket in a thread: tells its modes, picks one on a request."""

    def __init__(
        self, path: Path, slots: SlotsState | None = SLOTS, answers: bool = True, strips: tuple[StripState, ...] = ()
    ):
        self.slots = slots
        self.strips = strips
        self.answers = answers
        self.requests: list[Request] = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(path))
        self.server.listen(1)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        connection, _ = self.server.accept()
        with connection, connection.makefile("rb") as lines:
            # an older line first, which the client skips
            snapshot = Snapshot("abc", True, True, None, self.strips, slots=self.slots, daemon_version="1.0")
            connection.sendall(b'{"version": 0}\n' + encode(snapshot))
            for line in lines:
                request = decode_request(line)
                self.requests.append(request)
                assert isinstance(request, SetMode)
                if not self.answers:
                    return
                if request.mode == "nope":
                    reply = Reply("mode", False, "There is no mode nope (auto, default, gaming)")
                else:
                    reply = Reply("mode", True, "gaming" if request.mode in ("gaming", "+1") else "default")
                with contextlib.suppress(OSError):
                    connection.sendall(encode_reply(reply))

    def close(self) -> None:
        self.server.close()
        self.thread.join(2)


def test_mode_lists_and_picks_the_modes(live_socket: Path) -> None:
    fake = FakeModes(live_socket)
    assert invoke("mode").output.splitlines() == ["* default", "  gaming", "picked by the rules"]
    fake.close()
    for args, shown, sent in (
        (("gaming",), "Mode gaming", "gaming"),
        (("--next",), "Mode gaming", "+1"),
        (("--previous",), "Mode default", "-1"),
        (("auto",), "Mode default", "auto"),
    ):
        live_socket.unlink()
        fake = FakeModes(live_socket)
        assert invoke("mode", *args).output.strip() == shown
        assert fake.requests == [SetMode(sent)]
        fake.close()


def test_mode_by_hand_and_errors(live_socket: Path) -> None:
    fake = FakeModes(live_socket, dataclasses.replace(SLOTS, mode_pick="default"))
    assert invoke("mode").output.splitlines()[-1] == "picked by hand"
    fake.close()
    live_socket.unlink()
    fake = FakeModes(live_socket)
    result = CliRunner().invoke(cli.main, ["mode", "nope"])
    assert "There is no mode nope" in result.output
    fake.close()
    live_socket.unlink()
    fake = FakeModes(live_socket, answers=False)
    assert "did not pick the mode" in CliRunner().invoke(cli.main, ["mode", "gaming"]).output
    fake.close()
    live_socket.unlink()
    fake = FakeModes(live_socket, None)
    assert "older than this program, restart it" in CliRunner().invoke(cli.main, ["mode"]).output
    fake.close()


PHONES = StripState(
    "cyan",
    ("Phones", "46%"),
    {"rec": "off", "solo": "off", "mute": "flash", "select": "on"},
    4,
    "dot",
    0.46,
    False,
    9,
    controls={"fader": "the volume"},
)
DARK = StripState("off", ("", ""), dict.fromkeys(("rec", "solo", "mute", "select"), "off"), 0, "dot", None, False, 0)
SHOWING = dataclasses.replace(
    SLOTS,
    slots=(
        SlotView(1, 0, "out", None, None, ("shows out",)),
        SlotView(2, 0, None, "people", None, ("shows people",)),
    ),
    states=(StateView("call", True, False, None, "mumble runs", "auto"),),
    waiting={"apps": ("app:mpv",)},
)


def test_status_tells_what_each_strip_shows(live_socket: Path) -> None:
    fake = FakeModes(live_socket, SHOWING, strips=(PHONES, DARK))
    assert invoke("status").output.splitlines() == [
        "Daemon 1.0: control surface connected, sound server connected",
        "Mode: default (picked by the rules)",
        "States on: call (mumble runs)",
        "Strip 1: out",
        "    'Phones' / '46%', cyan, fader 46 %, meter 9/14, ring 4/11, LEDs: mute flash, select",
        "    fader: the volume",
        "Strip 2: people (none left, dark)",
        "    '' / '', off, fader unknown, meter 0/14, ring 0/11, LEDs: off",
        "No strip for: mpv (pool apps: its slots show others, or no slot names it)",
    ]
    fake.close()
    live_socket.unlink()
    fake = FakeModes(live_socket, SHOWING, strips=(PHONES, DARK))
    data = json.loads(invoke("status", "--json").output)
    assert data["states_on"] == {"call": "mumble runs"}
    assert data["strips"][0] | {"controls": {}} == {
        "strip": 1,
        "slot": {"channel": "out", "pool": None, "member": None},
        "lcd": ["Phones", "46%"],
        "color": "cyan",
        "leds": PHONES.leds,
        "fader": 0.46,
        "touched": False,
        "meter": 9,
        "ring": 4,
        "ring_mode": "dot",
        "controls": {},
    }
    fake.close()


def test_why_and_mode_as_json(live_socket: Path) -> None:
    for args, expected in (
        (
            ("why", "1", "--json"),
            {
                "slot": 1,
                "candidate": 0,
                "channel": "out",
                "pool": None,
                "member": None,
                "why": ["shows out"],
                "hold": None,
                "then": None,
            },
        ),
        (("why", "out", "--json"), {"channel": "out", "where": "on slot 1", "hold": None}),
        (("mode", "--json"), {"mode": "default", "by_hand": False, "modes": ["default"]}),
    ):
        fake = FakeModes(live_socket, SHOWING)
        assert json.loads(invoke(*args).output) == expected
        fake.close()
        live_socket.unlink()


class FakeReload:
    """A daemon that answers a `Reload` with `reply` (or tells no features, like an older daemon)."""

    def __init__(self, path: Path, reply: Reply | None):
        self.reply = reply
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(path))
        self.server.listen(1)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        connection, _ = self.server.accept()
        with connection, connection.makefile("rb") as lines:
            features = ("reload",) if self.reply is not None else ()
            connection.sendall(encode(Snapshot("abc", True, True, None, (), features=features)))
            for line in lines:
                assert isinstance(decode_request(line), Reload)
                assert self.reply is not None
                with contextlib.suppress(OSError):
                    connection.sendall(encode_reply(self.reply))

    def close(self) -> None:
        self.server.close()
        self.thread.join(2)


def test_reload_tells_whether_the_daemon_runs_the_file(live_socket: Path) -> None:
    data = {"file": "/home/me/config.toml", "hash": "abc"}
    for reply, code, output in (
        (Reply("reload", True, "loaded", data=data), 0, "/home/me/config.toml: loaded"),
        (Reply("reload", True, "running", data=data), 0, "/home/me/config.toml: running already, unchanged"),
        (Reply("reload", False, "channel.x.type: wrong", data=data), 1, "channel.x.type: wrong"),
        (None, 5, "older than this program"),
    ):
        with contextlib.suppress(FileNotFoundError):
            live_socket.unlink()
        fake = FakeReload(live_socket, reply)
        result = CliRunner().invoke(cli.main, ["reload"])
        assert (result.exit_code, output in result.output) == (code, True), result.output
        fake.close()
    live_socket.unlink()
    fake = FakeReload(live_socket, Reply("reload", False, "channel.x.type: wrong", data=data))
    result = CliRunner().invoke(cli.main, ["reload", "--json"])
    assert result.exit_code == 1
    assert json.loads(result.output) == {
        "file": "/home/me/config.toml",
        "running": False,
        "loaded": False,
        "error": "channel.x.type: wrong",
    }
    fake.close()
    live_socket.unlink()
    assert CliRunner().invoke(cli.main, ["reload"]).exit_code == 4


class FakeSleep(FakeReload):
    """A daemon that sleeps (`asleep`) and answers each `SetSleep` with what it does then."""

    def __init__(self, path: Path, asleep: bool):
        self.asleep = asleep
        self.asked: list[bool | None] = []
        super().__init__(path, None)

    def _serve(self) -> None:
        connection, _ = self.server.accept()
        with connection, connection.makefile("rb") as lines:
            connection.sendall(encode(Snapshot("abc", True, True, None, (), features=("sleep",), asleep=self.asleep)))
            for line in lines:
                request = decode_request(line)
                assert isinstance(request, SetSleep)
                self.asked.append(request.on)
                self.asleep = not self.asleep if request.on is None else request.on
                with contextlib.suppress(OSError):
                    connection.sendall(encode_reply(Reply("sleep", True, "on" if self.asleep else "off")))


def test_sleep_puts_the_control_surface_to_sleep_or_tells_whether_it_sleeps(live_socket: Path) -> None:
    for args, asked, output in (
        (["sleep"], [], "Sleep: off"),
        (["sleep", "on"], [True], "Sleep: on"),
        (["sleep", "toggle", "--json"], [None], '{\n  "asleep": true\n}'),
    ):
        with contextlib.suppress(FileNotFoundError):
            live_socket.unlink()
        fake = FakeSleep(live_socket, asleep=False)
        result = CliRunner().invoke(cli.main, args)
        fake.close()
        assert (result.exit_code, result.output.strip(), fake.asked) == (0, output, asked)
    live_socket.unlink()
    assert CliRunner().invoke(cli.main, ["sleep", "on"]).exit_code == 4


def test_status_tells_whether_the_daemon_runs_the_file(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("running")
    snapshot = Snapshot("abc", True, True, None, (), config_file=str(path), file_taken=text_hash("running"))
    assert config_state(snapshot) == {"file": str(path), "state": "running", "error": None}
    path.write_text("edited")
    assert config_state(snapshot)["state"] == "changed"
    rejected = dataclasses.replace(snapshot, file_rejected=text_hash("edited"), file_error="line 1: wrong")
    assert config_state(rejected) == {"file": str(path), "state": "rejected", "error": "line 1: wrong"}
    assert config_state(dataclasses.replace(rejected, last_good=True))["state"] == "last_good"
    assert config_state(dataclasses.replace(snapshot, config_file=None))["state"] == "unknown"
