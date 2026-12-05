"""
The service and the file in the window in Qt Quick: installing, starting and stopping the service, saving and
applying, closing with unsaved changes.
"""

import dataclasses
from pathlib import Path

import pytest
from PyQt6.QtCore import QObject

from tests.gui.quick.conftest import MakeUi
from tests.support.dialogs import FakeDialogs
from tests.support.gui import MISSING, RUNNING, STOPPED, FakeLiveDaemon, strip_state
from tests.support.instance import RecordingInstance
from tests.support.packaging import install_package
from tests.support.quick import Ui
from tests.support.systemd import FakeSystemctl
from xtouch_daemon.gui.domain.code_check import Codes
from xtouch_daemon.gui.quick.details import Entry
from xtouch_daemon.gui.quick.window import service as service_module
from xtouch_daemon.gui.quick.window.dialogs import CANCEL, DISCARD, SAVE, YES
from xtouch_daemon.gui.quick.window.service import ServiceBackend
from xtouch_daemon.system import systemd
from xtouch_daemon.system.systemd import UNIT_NAME, unit_file, unit_path

CHECKOUT = "/home/me/xtouch-daemon/.venv/bin/xtouch-daemon"


def controls(ui: Ui) -> ServiceBackend:
    return ui.app.shell._controls  # pyright: ignore[reportPrivateUsage]


def popup(ui: Ui, name: str) -> QObject:
    """A popup of the window by its `objectName` (a popup is no item: it is a child of the item it is declared in)."""
    for item in ui.all_items():
        for child in item.children():
            if child.objectName() == name:
                return child
    raise AssertionError(f"no popup named {name!r}")


def entries(ui: Ui) -> list[Entry]:
    """The rows of the popover of the service pill (built as when it opens)."""
    popover = controls(ui).details
    popover.refresh()
    return [entry for entry in popover._content.entries if isinstance(entry, Entry)]  # pyright: ignore[reportPrivateUsage]


def details(ui: Ui, title: str) -> Entry | None:
    return next((entry for entry in entries(ui) if entry.title == title), None)


def actions(ui: Ui, title: str = "Service") -> list[str]:
    entry = details(ui, title)
    return [text for text, _ in entry.actions] if entry is not None else []


def do(ui: Ui, text: str, title: str = "Service") -> None:
    """Presses the button `text` of the row `title` in the popover of the service pill."""
    entry = details(ui, title)
    assert entry is not None
    dict(entry.actions)[text]()
    ui.settle()


def status(ui: Ui) -> str:
    return ui.app.shell.statusText


def unit_properties(state: str, unit: Path, program: str) -> str:
    """`systemctl show` of a service with its unit file and the program it starts."""
    return f"{state}FragmentPath={unit}\nExecStart={{ path={program} ; argv[]={program} run ; ignore_errors=no }}\n"


def write_user_unit() -> None:
    unit_path().parent.mkdir(parents=True)
    unit_path().write_text(unit_file(CHECKOUT))


@pytest.mark.parametrize(
    ("properties", "pill", "tone", "button", "command"),
    [
        (MISSING, "not installed", "warn", "Install and start", ["systemctl", "--user", "daemon-reload"]),
        (STOPPED, "stopped", "neutral", "Start", ["systemctl", "--user", "enable", "--now", "--no-block", UNIT_NAME]),
        (RUNNING, "running", "good", "Restart", ["systemctl", "--user", "restart", "--no-block", UNIT_NAME]),
    ],
)
def test_the_service_is_shown_and_controlled(
    make_ui: MakeUi,
    systemctl: FakeSystemctl,
    dialogs: FakeDialogs,
    monkeypatch: pytest.MonkeyPatch,
    properties: str,
    pill: str,
    tone: str,
    button: str,
    command: list[str],
):
    monkeypatch.setattr(service_module, "executable", lambda: "/opt/xtouch-daemon")
    systemctl.properties = properties
    ui = make_ui()
    assert (ui.text("service_pill"), ui.item("service_pill").property("tone")) == (pill, tone)
    # what needs doing is next to the pill; Restart of a running service is in the popover only
    assert ui.shows("service_button") is (properties != RUNNING)
    if properties != RUNNING:
        assert ui.text("service_button") == button
    dialogs.answer = YES

    do(ui, button)

    assert command in systemctl.commands
    assert status(ui).endswith("the service…")
    # installing and starting ask first, a restart of the running service doesn't
    assert len(dialogs.shown) == (0 if properties == RUNNING else 1)


def test_the_service_is_stopped_and_can_be_started_again(ui: Ui, systemctl: FakeSystemctl, dialogs: FakeDialogs):
    def stop(command: list[str]) -> str:
        if command[2] == "stop":
            systemctl.properties = STOPPED
        return systemctl(command)

    ui.app.shell.service._run = stop
    do(ui, "Stop")

    assert ["systemctl", "--user", "stop", "--no-block", UNIT_NAME] in systemctl.commands
    # stopped, not disabled: it starts again with the next session
    assert ["systemctl", "--user", "disable", UNIT_NAME] not in systemctl.commands
    assert status(ui) == "Stopping the service…"
    assert dialogs.shown == []
    assert (ui.text("service_pill"), ui.text("service_button")) == ("stopped", "Start")
    assert actions(ui) == ["Start"]


@pytest.mark.parametrize("answer", [YES, "no"])
def test_the_unit_that_overrides_the_package_can_be_removed(
    make_ui: MakeUi, systemctl: FakeSystemctl, dialogs: FakeDialogs, answer: str
):
    install_package()
    write_user_unit()
    systemctl.properties = unit_properties(RUNNING, unit_path(), CHECKOUT)
    ui = make_ui()
    unit = details(ui, "Unit")
    assert unit is not None
    assert unit.status is not None
    assert unit.status.tip.endswith("It overrides the unit of the package.")
    dialogs.answer = answer

    do(ui, "Use the packaged unit", "Unit")

    assert dialogs.shown[0].startswith(f"Remove {unit_path()}?")
    if answer == "no":
        assert unit_path().exists()
        assert ["systemctl", "--user", "disable", UNIT_NAME] not in systemctl.commands
        return
    assert not unit_path().exists()
    assert ["systemctl", "--user", "restart", "--no-block", UNIT_NAME] in systemctl.commands
    assert status(ui) == f"Removed {unit_path()}: the service uses the unit of the package."
    assert actions(ui, "Unit") == []


def test_restart_stands_out_when_the_daemon_runs_an_older_version(
    make_ui: MakeUi,
    systemctl: FakeSystemctl,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    monkeypatch.setattr(service_module, "executable", lambda: "/usr/bin/xtouch-daemon")
    systemctl.properties = unit_properties(RUNNING, systemd.PACKAGED_UNIT, "/usr/bin/xtouch-daemon")
    import tempfile

    with tempfile.TemporaryDirectory(prefix="xtg-") as directory:
        live = FakeLiveDaemon(Path(directory) / "live.sock")
        ui = make_ui(live_socket=live.path, extra={"codes": Codes("0.2.0", lambda: "0.2.0", checkout=False)})
        try:
            ui.wait_until(lambda: bool(live.clients))
            current = dataclasses.replace(_snapshot(ui, live), daemon_version="0.2.0")
            live.send(current)
            ui.wait_until(lambda: ui.app.shell.live.snapshot is not None)
            ui.app.shell.refresh_service()
            assert not ui.shows("service_button")

            # after an upgrade of the package
            live.send(dataclasses.replace(current, daemon_version="0.1.0"))
            ui.wait_until(
                lambda: ui.app.shell.live.snapshot is not None and ui.app.shell.live.snapshot.daemon_version == "0.1.0"
            )
            ui.app.shell.refresh_service()

            assert ui.text("service_button") == "Restart"
            assert ui.shows("service_button")
            assert ui.item("service_button").property("highlighted") is True
            assert ui.item("service_button").property("tip") == (
                "The daemon runs version 0.1.0, 0.2.0 is installed: restart it to run 0.2.0"
            )
            # the window runs the installed version
            assert not ui.shows("outdated_bar")
        finally:
            ui.app.shell.live.disconnect_from_daemon()
            live.close()


def _snapshot(ui: Ui, live: FakeLiveDaemon):
    saved = ui.app.shell.document.saved_config
    assert saved is not None
    from xtouch_daemon.live.messages import Snapshot, fingerprint

    strips = tuple(strip_state() for _ in range(8))
    return Snapshot(fingerprint(saved), True, sound_server=True, mqtt=None, strips=strips)


def test_a_changed_mqtt_section_offers_a_restart_instead_of_a_reload(
    ui: Ui, daemon: RecordingInstance, systemctl: FakeSystemctl
):
    ui.app.editor.document.add_section("mqtt")
    ui.app.editor.document.set(("mqtt", "host"), "broker")
    ui.app.editor.edited()

    assert ui.app.shell.save()
    ui.settle()

    assert daemon.reloads == []
    assert status(ui) == "Saved. The [mqtt] section changed: restart the service to use the configuration."
    assert ui.shows("restart_button")

    ui.click("restart_button")
    assert systemctl.commands[-2] == ["systemctl", "--user", "restart", "--no-block", UNIT_NAME]
    assert status(ui) == "Restarting the service…"
    assert not ui.shows("restart_button")


def test_a_daemon_started_elsewhere_is_shown_and_reloaded(make_ui: MakeUi, path: Path):
    daemon = RecordingInstance(4242, path.resolve(), systemd=False)
    ui = make_ui(find_daemon=lambda: daemon)

    assert (ui.text("service_pill"), ui.item("service_pill").property("tone")) == ("running elsewhere", "good")
    assert "process 4242" in ui.item("service_pill").property("tip")
    assert not ui.shows("service_button")
    assert [entry.title for entry in entries(ui)] == ["Service"]
    assert actions(ui) == []

    ui.app.editor.document.set(("device", "name"), "Other")
    ui.app.editor.edited()
    assert ui.app.shell.save()

    assert daemon.reloads == [4242]
    assert status(ui) == "Saved and reloaded: the device shows the new configuration."
    # the window restarts only the service
    assert not ui.shows("restart_button")


def test_invalid_changes_are_not_saved(ui: Ui, dialogs: FakeDialogs, path: Path):
    ui.app.editor.document.set(("behavior", "max_volume"), "loud")
    ui.app.editor.edited()
    assert ui.app.shell.problems

    assert not ui.app.shell.save()

    assert dialogs.titles == ["Not saved"]
    assert "loud" not in path.read_text()


def test_revert_drops_the_changes(ui: Ui):
    ui.app.editor.document.unset(("channel", "browser"))
    ui.app.editor.edited()
    ui.settle()

    ui.click("revert_button")

    assert ui.app.editor.document.get(("channel", "browser", "label")) == "Browser"
    assert status(ui) == "Reverted to the file. Ctrl+Z brings the changes back."


def test_undo_and_redo_say_so(ui: Ui):
    ui.app.editor.document.set(("behavior", "max_volume"), 110)
    ui.app.editor.edited()
    ui.settle()

    ui.click("undo_button")
    assert (status(ui), ui.app.editor.document.get(("behavior", "max_volume"))) == ("Undone.", 120)
    ui.click("redo_button")
    assert (status(ui), ui.app.editor.document.get(("behavior", "max_volume"))) == ("Redone.", 110)


@pytest.mark.parametrize(
    ("answer", "closed", "saved"),
    [(DISCARD, True, False), (SAVE, True, True), (CANCEL, False, False)],
)
def test_closing_asks_about_unsaved_changes(
    ui: Ui, path: Path, dialogs: FakeDialogs, answer: str, closed: bool, saved: bool
):
    ui.app.editor.document.set(("behavior", "max_volume"), 110)
    ui.app.editor.edited()
    dialogs.answer = answer

    ui.window.close()
    ui.settle()

    assert ui.window.isVisible() is not closed
    assert dialogs.shown == ["Save the changes before closing?"]
    assert ("max_volume = 110" in path.read_text()) == saved
    dialogs.answer = DISCARD


def test_after_an_upgrade_the_window_asks_to_be_opened_again(make_ui: MakeUi):
    ui = make_ui(extra={"codes": Codes("0.2.0", lambda: "0.3.0", checkout=False)})
    ui.app.shell.refresh_preview()

    assert ui.shows("outdated_bar")
    assert ui.app.shell.outdatedMessage == (
        "This window runs version 0.2.0, 0.3.0 is installed. Close the GUI and open it again."
    )
