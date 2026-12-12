"""
`channel`: the channels of the running daemon, and actions on them (`live.Act`), with their exit codes.
"""

import contextlib
import dataclasses
import json
import socket
import threading
from pathlib import Path

from click.testing import CliRunner

from xtouch_daemon import cli
from xtouch_daemon.live.codec import decode_request, encode, encode_reply
from xtouch_daemon.live.messages import Act, ChannelView, Reply, Request, Snapshot

MAIN = ChannelView("main_output", ("Phones", "Speaker", "Buds"), ("Phones", "Speaker"), "Speaker")


class FakeDaemon:
    """A daemon on a socket in a thread, for one connection: tells its channels, answers an `Act` with `reply`."""

    def __init__(self, path: Path, reply: Reply | None = None, features: tuple[str, ...] = ("act",)):
        self.reply = reply
        self.snapshot = Snapshot("abc", True, True, None, (), features=features, channels=(MAIN, ChannelView("mic")))
        self.requests: list[Request] = []
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(str(path))
        self.server.listen(1)
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        connection, _ = self.server.accept()
        with connection, connection.makefile("rb") as lines:
            connection.sendall(encode(self.snapshot))
            for line in lines:
                self.requests.append(decode_request(line))
                assert self.reply is not None
                # the switch is on its way, and then done
                choosing = dataclasses.replace(MAIN, choice="Phones", choosing=True)
                done = dataclasses.replace(MAIN, choice="Phones")
                with contextlib.suppress(OSError):
                    connection.sendall(
                        encode_reply(self.reply)
                        + encode(dataclasses.replace(self.snapshot, channels=(choosing,)))
                        + encode(dataclasses.replace(self.snapshot, channels=(done,)))
                    )

    def close(self) -> None:
        self.server.close()
        self.thread.join(2)


def run(path: Path, *args: str, reply: Reply | None = None, features: tuple[str, ...] = ("act",)) -> tuple:
    path.unlink(missing_ok=True)
    fake = FakeDaemon(path, reply, features)
    result = CliRunner().invoke(cli.main, list(args))
    fake.close()
    return result.exit_code, result.output, fake.requests


def test_channel_lists_shows_and_chooses(live_socket: Path) -> None:
    assert run(live_socket, "channel")[1].splitlines() == ["main_output  Speaker", "mic"]
    assert run(live_socket, "ch", "main_output")[1].splitlines() == ["  Phones", "* Speaker", "- Buds"]
    assert json.loads(run(live_socket, "channel", "main_output", "--json")[1])["available"] == ["Phones", "Speaker"]

    chosen = Reply("act", True, "main_output: Phones", data={"channel": "main_output", "choice": "Phones"})
    code, output, requests = run(live_socket, "ch", "main_output", "choose", "--toggle", "Phones,Buds", reply=chosen)
    assert (code, output) == (0, "main_output: Phones\n")
    assert requests == [Act("channel:main_output", "choose", {"step": 1, "only": ["Phones", "Buds"]})]
    code, output, requests = run(
        live_socket, "channel", "main_output", "choose", "phones", "--wait", "--json", reply=chosen
    )
    assert (code, json.loads(output)) == (0, {"channel": "main_output", "choice": "Phones"})
    assert requests == [Act("channel:main_output", "choose", {"choice": "phones"})]


def test_channel_exit_codes(live_socket: Path) -> None:
    refused = Reply("act", False, "Buds is not there", code="not_there")
    assert run(live_socket, "channel", "main_output", "choose", "Buds", reply=refused)[:2] == (
        1,
        "Error: Buds is not there\n",
    )
    none = Reply("act", False, "None of Buds is there", code="none_there")
    assert run(live_socket, "channel", "main_output", "choose", "--next", "--only", "Buds", reply=none)[0] == 3
    assert CliRunner().invoke(cli.main, ["channel", "main_output", "choose"]).exit_code == 2
    assert run(live_socket, "channel", "main_output", features=())[0] == 5
    live_socket.unlink()
    assert CliRunner().invoke(cli.main, ["channel"]).exit_code == 4


def test_channel_volume_mute_and_loudness_send_their_actions(live_socket: Path) -> None:
    done = Reply("act", True, "main_output: 45%", data={"channel": "main_output", "volume": 45})

    def sent(*args: str) -> list[Request]:
        code, _, requests = run(live_socket, "ch", "main_output", *args, reply=done)
        assert code == 0
        return requests

    # a negative number is a change, not an option
    assert sent("volume", "-5") == [Act("channel:main_output", "volume", {"delta": -5})]
    assert sent("volume", "+5", "--json") == [Act("channel:main_output", "volume", {"delta": 5})]
    assert sent("volume", "40") == [Act("channel:main_output", "volume", {"volume": 40})]
    assert sent("mute") == [Act("channel:main_output", "mute", {"toggle": True})]
    assert sent("loudness", "off") == [Act("channel:main_output", "loudness", {"on": False})]
    assert sent("loudness-profile", "--next") == [Act("channel:main_output", "loudness_profile", {"step": 1})]
    assert CliRunner().invoke(cli.main, ["channel", "main_output", "volume", "loud"]).exit_code == 2
    assert CliRunner().invoke(cli.main, ["channel", "main_output", "loudness-profile"]).exit_code == 2
