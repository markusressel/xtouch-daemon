import dataclasses
from pathlib import Path

import pytest

from xtouch_daemon.gui.domain import voip
from xtouch_daemon.gui.domain.sources import Suggestion
from xtouch_daemon.gui.domain.voip import (
    MUMBLE,
    TEAMSPEAK,
    PluginSetup,
    install_hint,
    participants,
    voip_status,
)
from xtouch_daemon.live.messages import Snapshot, VoipClient, VoipState
from xtouch_daemon.voip import mumble, teamspeak


def snapshot(state: VoipState | None) -> Snapshot:
    return Snapshot("abc", True, True, None, (), voip=state)


VOIP = VoipState("bridge", True, "mumble", "Lobby", 2, ("Ann", "Bob"))


def test_the_people_in_the_voice_chat_are_suggested():
    assert participants(snapshot(VOIP)) == (
        Suggestion("Ann", "in the voice chat now"),
        Suggestion("Bob", "in the voice chat now"),
    )
    assert participants(snapshot(None)) == ()
    assert participants(None) == ()


def test_what_install_does():
    assert install_hint(MUMBLE, PluginSetup(None, False, None, False)).startswith("Mumble is not installed")
    assert "the package teamspeak3" in install_hint(TEAMSPEAK, PluginSetup(None, False, None, False))
    assert install_hint(MUMBLE, PluginSetup(None, False, None, True)).startswith("There is no plugin to install")
    assert install_hint(MUMBLE, PluginSetup(None, True, None, True)).startswith("Builds the plugin")
    assert install_hint(TEAMSPEAK, PluginSetup(Path("/b"), False, None, True)) == (
        'Copies it into ~/.ts3client/plugins; then TeamSpeak needs "Reload All" in Tools, Options, Addons.'
    )


def test_the_setups_of_the_clients(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(mumble, "setup", lambda: mumble.Setup(Path("/b"), True, Path("/i"), True))
    monkeypatch.setattr(teamspeak, "setup", lambda: teamspeak.Setup(None, False, None, True))
    assert voip.mumble_setup() == PluginSetup(Path("/b"), True, Path("/i"), True)
    assert voip.teamspeak_setup() == PluginSetup(None, False, None, True)
    assert not voip.teamspeak_setup().installable


def test_the_status_lists_each_client_with_its_channel():
    both = VoipState(
        "bridge",
        True,
        "mumble, teamspeak",
        "Lobby",
        3,
        clients=(VoipClient("mumble", "Lobby"), VoipClient("teamspeak")),
    )
    status = voip_status(snapshot(both))
    assert (status.text, status.tip) == ("Mumble and TeamSpeak connected", "3 people: Mumble in Lobby, TeamSpeak.")
    one = dataclasses.replace(both, client="mumble", participants=1, clients=(VoipClient("mumble", "Lobby"),))
    assert voip_status(snapshot(one)).tip == "1 person in Lobby."
