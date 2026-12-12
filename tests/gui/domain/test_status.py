import dataclasses
from pathlib import Path
from typing import Any

import pytest

from xtouch_daemon.config.files import parse_config
from xtouch_daemon.gui.domain.status import (
    ChangesFacts,
    DeviceOffer,
    Status,
    Switch,
    Tone,
    changes_status,
    device_offer,
    log_unavailable,
    offers_virtual_device,
    outdated,
    preview_status,
    unit_status,
)
from xtouch_daemon.live.messages import FEATURES, Snapshot, fingerprint
from xtouch_daemon.system import systemd
from xtouch_daemon.system.instance import Instance
from xtouch_daemon.system.systemd import ServiceState

CONFIG = parse_config('[channel.out]\ntype = "output"\nlabel = "Out"\n[slots]\n1 = "out"\n')
OTHER = parse_config('[channel.mic]\ntype = "input"\nlabel = "Mic"\n[slots]\n1 = "mic"\n')
PATH = Path("/home/me/config.toml")
DAEMON = Instance(42, PATH, systemd=True)


def snapshot(device: bool = True, config: str = fingerprint(CONFIG)) -> Snapshot:
    return Snapshot(config, device, sound_server=True, mqtt=None, strips=())


def test_the_preview_says_whether_it_is_live():
    assert preview_status(DAEMON, snapshot(), "X-Touch-Ext") == Status(
        "Live", Tone.GOOD, "The strips show what the device shows right now."
    )
    waiting = preview_status(DAEMON, snapshot(device=False), "X-Touch-Ext")
    assert (waiting.text, waiting.tone) == ("Live · not connected", Tone.WARN)
    assert "X-Touch-Ext" in waiting.tip
    alone = preview_status(None, None, "X-Touch-Ext")
    assert (alone.text, alone.tone) == ("No daemon", Tone.WARN)
    assert alone.tip.startswith("The daemon is not running")
    # a daemon from before the live view
    assert "process 42" in preview_status(DAEMON, None, "X-Touch-Ext").tip


@pytest.mark.parametrize(
    ("device", "hosting", "text", "tone", "offered"),
    [
        (True, True, "Live", Tone.GOOD, False),
        (True, False, "Live · virtual device", Tone.GOOD, False),
        (False, True, "Live", Tone.NEUTRAL, False),
        (False, False, "Virtual device off", Tone.WARN, True),
    ],
)
def test_the_virtual_device_is_offered_while_the_daemon_waits_for_it(
    device: bool, hosting: bool, text: str, tone: Tone, offered: bool
):
    live = dataclasses.replace(snapshot(device=device), virtual=True)

    status = preview_status(DAEMON, live, "X-Touch-Ext", hosting=hosting)

    assert (status.text, status.tone) == (text, tone)
    assert offers_virtual_device(live, hosting) == offered
    assert ("mouse" in status.tip) == ((device and hosting) or offered)
    assert not offers_virtual_device(snapshot(device=False), hosting=False)


@pytest.mark.parametrize(
    ("daemon", "live", "modified", "applying", "text", "tone"),
    [
        (None, None, False, False, "Not running", Tone.NEUTRAL),
        (None, None, True, False, "Unsaved changes", Tone.NEUTRAL),
        (Instance(42, Path("/other.toml"), systemd=False), None, False, False, "Runs another file", Tone.WARN),
        (DAEMON, None, False, False, "Saved", Tone.NEUTRAL),
        (DAEMON, snapshot(), False, False, "Saved, running", Tone.GOOD),
        # the device runs the saved file: the changes are only in the editor
        (DAEMON, snapshot(), True, False, "Unsaved changes", Tone.NEUTRAL),
        (DAEMON, snapshot(config=fingerprint(OTHER)), False, True, "Applying…", Tone.NEUTRAL),
        (DAEMON, snapshot(config=fingerprint(OTHER)), False, False, "Not on the device yet", Tone.WARN),
        # the file had errors at the start
        (
            DAEMON,
            dataclasses.replace(snapshot(config=fingerprint(OTHER)), last_good=True),
            False,
            False,
            "Runs the last good version",
            Tone.WARN,
        ),
    ],
)
def test_whether_the_device_runs_the_saved_file(
    daemon: Instance | None, live: Snapshot | None, modified: bool, applying: bool, text: str, tone: Tone
):
    status = changes_status(
        ChangesFacts(daemon=daemon, snapshot=live, path=PATH, saved=CONFIG, modified=modified, applying=applying)
    )
    assert (status.text, status.tone) == (text, tone)


def facts(live: Snapshot, **changes: Any) -> ChangesFacts:
    """The facts of a window with unsaved changes, and the daemon runs the saved file."""
    return ChangesFacts(daemon=DAEMON, snapshot=live, path=PATH, saved=CONFIG, modified=True, **changes)


def test_a_saved_file_with_errors_is_not_what_the_device_runs():
    assert (
        changes_status(ChangesFacts(daemon=DAEMON, snapshot=snapshot(), path=PATH, saved=None, modified=False)).tone
        == Tone.WARN
    )


def test_changes_tried_on_the_device_are_not_the_saved_file():
    preview = dataclasses.replace(snapshot(config=fingerprint(OTHER)), preview=True)

    # of this window, with the document as it is
    ours = changes_status(facts(preview, previewed=True))
    assert (ours.text, ours.tone) == ("On the device, not saved", Tone.WARN)
    assert "brings back the saved file" in ours.tip
    # of another window, or of a version of the document before
    other = changes_status(facts(preview))
    assert (other.text, other.tone) == ("Unsaved changes", Tone.WARN)
    assert other.tip.startswith("Another window previews.")
    # with problems, the device keeps what it has
    paused = changes_status(facts(preview, trying=True, problems=True))
    assert paused.text == "Paused: problems"


def test_the_unit_in_effect_is_the_packaged_one_or_where_it_comes_from():
    assert unit_status(ServiceState(installed=False, active="inactive", enabled=False), overrides=False) is None
    packaged = ServiceState(True, "active", True, unit=systemd.PACKAGED_UNIT, program="/usr/bin/xtouch-daemon")
    assert unit_status(packaged, overrides=False) == Status("packaged", Tone.NEUTRAL, "The unit of the package.")
    user_unit = Path("/home/me/.config/systemd/user/xtouch-daemon.service")
    checkout = ServiceState(
        True, "active", True, unit=user_unit, program="/home/me/xtouch-daemon/.venv/bin/xtouch-daemon"
    )
    program = "/home/me/xtouch-daemon/.venv/bin/xtouch-daemon"
    assert unit_status(checkout, overrides=False) == Status(
        "own unit", Tone.NEUTRAL, f"Your own unit, which starts `{program}`."
    )
    # it hides the package's
    assert unit_status(checkout, overrides=True) == Status(
        "own unit", Tone.WARN, f"Your own unit, which starts `{program}`. It overrides the unit of the package."
    )
    # systemd did not tell the program
    unknown = unit_status(ServiceState(True, "inactive", True, unit=user_unit), overrides=False)
    assert unknown is not None
    assert unknown.tip == "Your own unit."


def versioned(version: str | None) -> Snapshot:
    return Snapshot("abc", True, sound_server=True, mqtt=None, strips=(), daemon_version=version)


@pytest.mark.parametrize(
    ("active", "program", "version", "reason"),
    [
        (
            "active",
            "/usr/bin/xtouch-daemon",
            "0.1.0",
            "The daemon runs version 0.1.0, 0.2.0 is installed: restart it to run 0.2.0",
        ),
        (
            "reloading",
            "/usr/bin/xtouch-daemon",
            "0.1.0",
            "The daemon runs version 0.1.0, 0.2.0 is installed: restart it to run 0.2.0",
        ),
        # it runs the installed version
        ("active", "/usr/bin/xtouch-daemon", "0.2.0", None),
        # an older daemon does not tell its version
        ("active", "/usr/bin/xtouch-daemon", None, None),
        # the service runs another installation than the GUI
        ("active", "/opt/xtouch-daemon", "0.1.0", None),
        # it does not run
        ("inactive", "/usr/bin/xtouch-daemon", "0.1.0", None),
    ],
)
def test_a_service_that_runs_an_older_version_should_restart(
    active: str, program: str, version: str | None, reason: str | None
):
    state = ServiceState(True, active, True, unit=systemd.PACKAGED_UNIT, program=program)

    assert outdated(state, versioned(version), "0.2.0", "/usr/bin/xtouch-daemon") == reason


def test_a_daemon_of_a_checkout_restarts_for_a_change_of_its_code():
    program = "/home/me/xtouch-daemon/.venv/bin/xtouch-daemon"
    state = ServiceState(True, "active", True, program=program)
    running = dataclasses.replace(versioned("0.3.0"), daemon_code="0.3.0+aaaaaaaaaaaa")

    assert outdated(state, running, "0.3.0+aaaaaaaaaaaa", program) is None
    assert outdated(state, running, "0.3.0+bbbbbbbbbbbb", program) == (
        "The daemon runs older code than the checkout: restart it to run the code there"
    )


def test_without_a_live_view_the_version_is_not_known():
    state = ServiceState(True, "active", True, program="/usr/bin/xtouch-daemon")

    assert outdated(state, None, "0.2.0", "/usr/bin/xtouch-daemon") is None


def test_the_log_says_why_it_does_not_come():
    running = dataclasses.replace(snapshot(), features=FEATURES)
    assert log_unavailable(running, owned=True) is None
    # the device need not be there
    assert log_unavailable(dataclasses.replace(running, device=False), owned=True) is None
    none = log_unavailable(None, owned=False)
    assert none is not None
    assert none.short == "no daemon"
    other = log_unavailable(running, owned=False)
    assert other is not None
    assert other.short == "another user's daemon"
    old = log_unavailable(snapshot(), owned=True)
    assert old is not None
    assert "too old" in old.why


@pytest.mark.parametrize(
    ("file_virtual", "trying", "action", "switch"),
    [
        (True, False, "Switch to it", Switch.FILE),
        (False, True, "End the trial", Switch.TRIAL),
        # the trial wins: the file is not what the daemon runs with
        (True, True, "End the trial", Switch.TRIAL),
        (False, False, None, Switch.RESTART),
    ],
)
def test_the_device_is_offered_once_it_is_plugged_in_while_the_daemon_drives_the_virtual_one(
    file_virtual: bool, trying: bool, action: str | None, switch: Switch
):
    plugged = dataclasses.replace(snapshot(), virtual=True, device_plugged=True)

    offer = device_offer(plugged, "X-Touch-Ext", file_virtual, trying)

    assert offer is not None
    assert (offer.action, offer.switch) == (action, switch)
    assert offer.text.startswith("X-Touch-Ext is plugged in")


def test_without_the_device_or_the_virtual_device_nothing_is_offered():
    assert device_offer(None, "X-Touch-Ext", True, False) is None
    assert device_offer(dataclasses.replace(snapshot(), virtual=True), "X-Touch-Ext", True, False) is None
    # the daemon drives the device itself
    unplugged: DeviceOffer | None = device_offer(snapshot(), "X-Touch-Ext", True, False)
    assert unplugged is None
