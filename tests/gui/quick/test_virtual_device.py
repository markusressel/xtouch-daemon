"""
The virtual device the GUI hosts: the daemon on its socket, the mouse on the drawing as a hand, its pill and popover,
the offer in the pill while the daemon waits for it, and the way back to the device once it is plugged in.
"""

import dataclasses
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from PyQt6.QtCore import QPoint, QPointF, QProcess, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtNetwork import QLocalSocket
from pytestqt.qtbot import QtBot

from tests.gui.quick.conftest import MakeUi
from tests.gui.quick.device_support import FakeHand, Stage, device_of, drawing_of, live_ui, snapshot  # noqa: F401
from tests.support.dialogs import FakeDialogs
from tests.support.gui import FakeLiveDaemon, led_point
from tests.support.instance import RecordingInstance
from tests.support.quick import Ui
from xtouch_daemon.gui.domain.looks import UNKNOWN
from xtouch_daemon.gui.domain.tokens import Space
from xtouch_daemon.gui.quick.device.geometry import ENCODER, SLOT, button_rect, travel_y
from xtouch_daemon.gui.quick.device.strip import CHANGES, HOVER_TIPS, Hover, hover_tip
from xtouch_daemon.gui.quick.device.virtual_device import HostedDevice
from xtouch_daemon.gui.quick.forms.help import colors_of, tip_text
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Button
from xtouch_daemon.simulator.server import AlreadyServed


@pytest.fixture
def hosted(qtbot: QtBot, socket_dir: Path) -> HostedDevice:
    device = HostedDevice(socket_dir / "virtual-device.sock")
    device.start()
    return device


def connect(qtbot: QtBot, hosted: HostedDevice) -> QLocalSocket:
    """The daemon, connected to the hosted device."""
    daemon = QLocalSocket()
    daemon.connectToServer(str(hosted.path))
    qtbot.waitUntil(lambda: hosted.host is not None)
    return daemon


def test_the_daemon_drives_the_hosted_device(qtbot: QtBot, hosted: HostedDevice) -> None:
    daemon = connect(qtbot, hosted)
    daemon.write(protocol.lcd_text(0, 0, "Mic"))
    qtbot.waitUntil(lambda: hosted.device.text(0)[0] == "Mic    ")

    # a hand on it: the daemon hears of it
    hosted.touch(0, True)
    hosted.move(0, 0.5)
    hosted.press(0, Button.MUTE, True)
    hosted.turn(0, 1)
    hosted.push(0, True)
    expected = (
        protocol.fader_touched(0, True)
        + protocol.fader_moved(0, protocol.fader_value(0.5))
        + protocol.button(0, Button.MUTE, True)
        + protocol.encoder_turned(0, 1)
        + protocol.encoder_pressed(0, True)
    )
    received = bytearray()

    def arrived() -> bool:
        received.extend(daemon.readAll().data())
        return bytes(received) == expected

    qtbot.waitUntil(arrived)
    hosted.stop()
    hosted.stop()
    assert not hosted.path.exists()


def test_one_daemon_at_a_time(qtbot: QtBot, hosted: HostedDevice) -> None:
    first = connect(qtbot, hosted)
    second = QLocalSocket()
    second.connectToServer(str(hosted.path))
    qtbot.waitUntil(lambda: second.state() == QLocalSocket.LocalSocketState.UnconnectedState)

    assert hosted.host is not None
    first.disconnectFromServer()
    qtbot.waitUntil(lambda: hosted.host is None)
    hosted.stop()


def test_another_virtual_device_or_a_socket_left_behind(qtbot: QtBot, socket_dir: Path) -> None:
    path = socket_dir / "virtual-device.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as left:
        left.bind(str(path))
    first = HostedDevice(path)
    first.start()
    with pytest.raises(AlreadyServed):
        HostedDevice(path).start()
    first.stop()


# -- its pill and popover -------------------------------------------------------------------------------------------


@pytest.fixture
def hosting(qtbot: QtBot, make_ui: MakeUi, socket_dir: Path) -> Iterator[Ui]:
    """A window that hosts the virtual device."""
    ui = make_ui(virtual_socket=socket_dir / "virtual-device.sock")
    ui.app.shell.hosting.open_virtual_device()
    ui.grab()
    yield ui
    ui.app.shell.hosting.close_virtual_device()


def said(ui: Ui) -> list[str]:
    """What the status line of the window says from now on, one text after the other."""
    texts: list[str] = []
    ui.app.shell.statusChanged.connect(lambda: texts.append(ui.app.shell.statusText))
    return texts


def entries(ui: Ui, kind: str = "virtual") -> list[dict[str, Any]]:
    """The rows of the popover of the hosted device (what the pill opens), as QML gets them."""
    details = device_of(ui).virtual_details if kind == "virtual" else device_of(ui).live_details
    details.refresh()
    return details.entries


# -- a hand on the device -------------------------------------------------------------------------------------------


@pytest.fixture
def stage(qtbot: QtBot) -> Iterator[Stage]:
    stage = Stage(qtbot)
    stage.drawing.show_faces((UNKNOWN,) * protocol.STRIPS, None)
    yield stage
    stage.close()


def play(stage: Stage, hand: FakeHand) -> None:
    """Play, with the mouse a hand on `hand`."""
    stage.drawing.device_hand = hand
    stage.drawing.set_playing(True)


def test_the_mouse_is_a_hand_on_the_hosted_device(stage: Stage) -> None:
    hand = FakeHand()
    play(stage, hand)
    top = QPointF(SLOT.center().x(), travel_y(1.0))
    middle = QPointF(SLOT.center().x(), travel_y(0.5))

    stage.press(1, top)
    stage.move(1, middle)
    stage.release(1, middle)
    assert hand.done[0] == ("touch", 1, True)
    assert hand.done[1][:2] == ("move", 1)
    assert hand.done[-2][:3] == ("move", 1, 0.5)
    assert hand.done[-1] == ("touch", 1, False)

    # with Alt, the fader moves without a touch, like the device moving it by itself
    hand.done.clear()
    stage.press(1, middle, Qt.KeyboardModifier.AltModifier)
    assert hand.done == [("move", 1, 0.5, False)]
    stage.release(1, middle, Qt.KeyboardModifier.AltModifier)

    # a drag that starts on a button moves no fader
    hand.done.clear()
    stage.press(1, button_rect(2).center())
    stage.move(1, middle)
    stage.release(1, middle)
    assert [done[0] for done in hand.done] == ["press", "press"]

    hand.done.clear()
    stage.click(1, button_rect(2).center())
    stage.click(1, ENCODER)
    assert hand.done == [
        ("press", 1, Button.MUTE, True),
        ("press", 1, Button.MUTE, False),
        ("push", 1, True),
        ("push", 1, False),
    ]


def test_in_play_what_the_mouse_can_take_glows(stage: Stage) -> None:
    view = stage.drawing.strips[2]
    item = stage.strips[2]
    plain = stage.image()
    # not in the editor: there the mouse picks and moves strips
    stage.move(2, ENCODER)
    assert view.hovered is None
    play(stage, FakeHand())
    stage.move(2, QPointF(0, 0))
    looks: dict[str, Any] = {}
    for name, point in (
        ("knob", ENCODER),
        ("led", ENCODER + QPointF(0, -23)),
        ("button", button_rect(1).center()),
        ("fader", QPointF(SLOT.center().x(), travel_y(0.5))),
    ):
        stage.move(2, point)
        assert view.hovered is not None
        assert view.hovered.part == name
        looks[name] = stage.image()
        assert looks[name] != plain
        # and says what the mouse does with it
        assert item.property("tip") == HOVER_TIPS[name]
    # each glows where it is
    images = list(looks.values())
    assert all(a != b for index, a in enumerate(images) for b in images[index + 1 :])
    stage.move(2, QPointF(0, 0))
    assert view.hovered is None
    assert item.property("tip") == view.face_tip
    # the LEDs at the ends: all the way
    stage.move(2, led_point(0))
    assert item.property("tip") == HOVER_TIPS["ends"]


def test_a_part_tells_what_it_does_or_that_it_does_nothing() -> None:
    controls = {"mute": "Mutes Out; again unmutes it."}
    assert hover_tip(Hover("button", 2), controls) == f"Mutes Out; again unmutes it.\n{HOVER_TIPS['button']}"
    assert hover_tip(Hover("button", 0), controls) == f"Rec does nothing right now.\n{CHANGES}"
    assert hover_tip(Hover("knob"), controls) == f"The encoder does nothing right now.\n{CHANGES}"
    # a daemon that tells nothing of its controls (before 0.3.0): only what the mouse does
    assert hover_tip(Hover("button", 0), None) == HOVER_TIPS["button"]


def test_a_strip_that_changes_tells_its_tip_only_when_the_tip_changes(stage: Stage) -> None:
    # each `tipChanged` starts the delay of the tooltip over: a live strip (its meter) would never show it
    item = stage.strips[2]
    told: list[str] = []
    item.tipChanged.connect(lambda: told.append(item.property("tip")))
    for _ in range(3):
        stage.drawing.strips[2].changed()
    assert told == []
    play(stage, FakeHand())
    stage.move(2, ENCODER)
    assert told == [HOVER_TIPS["knob"]]


def test_a_drag_on_the_knob_shows_the_steps(stage: Stage) -> None:
    view = stage.drawing.strips[2]
    hand = FakeHand()
    play(stage, hand)
    stage.move(2, ENCODER)
    stage.press(2, ENCODER)
    hovered = stage.image()
    stage.move(2, ENCODER + QPointF(20, 0))
    assert view.encoder.dragging
    # the pointer and the ticks of the steps, instead of the glow
    assert stage.image() != hovered
    stage.release(2, ENCODER + QPointF(20, 0))
    assert not view.encoder.dragging
    assert sum(int(str(done[2])) for done in hand.done if done[0] == "turn") == 5


def test_without_a_hand_the_mouse_only_selects(stage: Stage) -> None:
    drawing = stage.drawing
    clicked: list[int] = []
    drawing.clicked.connect(clicked.append)

    stage.click(1, ENCODER)
    stage.click(1, ENCODER, Qt.MouseButton.RightButton)
    stage.move(1, ENCODER)
    # the right button only opens the menu (and picks, as the widgets did)
    assert clicked == [1, 1]

    # nothing to take, also with a hand; in Play a click selects nothing, and the selection is hidden
    drawing.show_faces(tuple(view.face for view in drawing.strips), 1)
    hand = FakeHand()
    play(stage, hand)
    stage.click(1, QPointF(0, 0))
    assert hand.done == []
    assert clicked == [1, 1]
    assert not drawing.strips[1].selected
    drawing.set_playing(False)
    assert drawing.strips[1].selected


def test_the_wheel_turns_the_encoder(stage: Stage) -> None:
    item = stage.strips[3]

    def wheel(delta: int) -> bool:
        event = QWheelEvent(
            QPointF(10, 10),
            QPointF(10, 10),
            QPoint(),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        item.wheelEvent(event)
        return event.isAccepted()

    assert not wheel(120)
    hand = FakeHand()
    play(stage, hand)
    assert wheel(240)
    assert hand.done == [("turn", 3, 2)]
    # a smooth wheel or a touchpad sends parts of a notch: they add up, the same both ways
    hand.done.clear()
    for delta in (30, 30, 30, 30, -30, -30, -30, -30, -30):
        wheel(delta)
    assert hand.done == [("turn", 3, 1), ("turn", 3, -1)]


def test_a_hand_that_goes_while_a_strip_is_held_does_nothing_more(stage: Stage) -> None:
    hand = FakeHand()
    play(stage, hand)
    stage.press(0, button_rect(1).center())
    assert hand.done == [("press", 0, Button.SOLO, True)]

    stage.drawing.device_hand = None
    stage.release(0, button_rect(1).center())

    assert hand.done == [("press", 0, Button.SOLO, True)]


# -- Play in the window ---------------------------------------------------------------------------------------------


def test_play_opens_the_virtual_device_the_daemon_waits_for(
    make_ui: MakeUi, live_daemon: FakeLiveDaemon, socket_dir: Path, dialogs: FakeDialogs
) -> None:
    path = socket_dir / "virtual-device.sock"
    ui = make_ui(live_socket=live_daemon.path, virtual_socket=path)
    device = device_of(ui)
    shell = ui.app.shell
    ui.wait_until(lambda: bool(live_daemon.clients))
    waiting = dataclasses.replace(snapshot(ui, device=False), virtual=True)
    live_daemon.send(waiting)
    ui.wait_until(lambda: device.liveStatus["text"] == "Virtual device off")
    assert device.offered
    assert "Play: opens the virtual device" in device.modeHint
    assert device.playEnabled

    ui.click("modePlay")

    assert shell.hosting.hosted is not None
    assert path.exists()
    assert device.playing
    assert drawing_of(ui).hand is shell.hosting.hosted
    # what the mouse plays on stands out
    assert (device.modeHint, device.handStatus["text"], device.handStatus["tone"]) == (
        "Playing on",
        "the virtual device",
        "warn",
    )
    assert ui.shows("handPill")
    assert ui.shows("virtualPill")
    # the pill follows the hint, as in a sentence
    hint, pill = ui.item("modeHint"), ui.item("handPill")
    ui.grab()
    assert pill.x() - (hint.x() + hint.width()) == pytest.approx(Space.S, abs=1)
    assert (device.liveStatus["text"], device.liveStatus["tone"]) == ("Live", "neutral")

    ui.grab()
    ui.click("virtualPill")
    ui.click("details_action_0_2")
    # gone from the screen at once
    assert not ui.shows("virtualPill")
    assert shell.hosting.hosted is None
    assert not path.exists()
    assert drawing_of(ui).hand is None

    # another one runs already
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as other:
        other.bind(str(path))
        other.listen()
        shell.hosting.open_virtual_device()
    assert shell.hosting.hosted is None
    assert "already runs" in dialogs.shown[-1]
    assert dialogs.titles[-1] == "Virtual device"


def test_closing_the_window_closes_the_virtual_device(make_ui: MakeUi, socket_dir: Path) -> None:
    path = socket_dir / "virtual-device.sock"
    ui = make_ui(virtual_socket=path)
    ui.app.shell.hosting.open_virtual_device()
    assert path.exists()

    ui.window.close()
    ui.settle()

    assert not path.exists()


def test_a_daemon_without_a_device_switches_to_the_virtual_one(
    make_ui: MakeUi, live_daemon: FakeLiveDaemon, socket_dir: Path, daemon: RecordingInstance
) -> None:
    ui = make_ui(
        live_socket=live_daemon.path, virtual_socket=socket_dir / "virtual-device.sock", find_daemon=lambda: daemon
    )
    device = device_of(ui)
    shell = ui.app.shell
    ui.wait_until(lambda: bool(live_daemon.clients))
    assert not ui.shows("useVirtualButton")
    live_daemon.send(snapshot(ui, device=False))
    ui.wait_until(lambda: ui.shows("useVirtualButton"))
    # the shell saves and applies the file
    ui.click("useVirtualButton")

    # saved and reloaded: the daemon switches to it, and the window hosts it
    assert device.document.get(("device", "virtual")) is True
    assert not device.document.modified
    assert daemon.reloads
    assert shell.hosting.hosted is not None
    shell.hosting.close_virtual_device()


def test_the_trial_starts_a_daemon_with_the_virtual_device(make_ui: MakeUi) -> None:
    started: list[Path] = []

    def launch(path: Path) -> QProcess:
        started.append(path)
        process = QProcess()
        process.start("sleep", ["30"])
        assert process.waitForStarted()
        return process

    ui = make_ui(find_daemon=lambda: None, extra={"launch_trial": launch})
    messages = said(ui)
    assert ui.shows("tryButton")

    ui.click("tryButton")

    assert started == [ui.app.editor.document.path]
    assert messages == ["Starting a daemon with the virtual device…"]
    # the window ends it with itself
    assert ui.app.shell.closeAllowed()


def test_a_tooltip_colors_the_name_of_what_the_strip_controls() -> None:
    colors = colors_of("dark")
    tip = tip_text("The volume of Buds.\nMutes Buds; Budsy and the slot stay", colors, ["Buds"])
    buds = f'<span style="color: {colors.channel}">Buds</span>'
    assert tip.count(buds) == 2
    assert "Budsy" in tip
    # the words of the configuration as in the help of an option, the line breaks kept
    assert f'<span style="color: {colors.slot}">slot</span>' in tip
    assert "<br>" in tip
    # a name that is markup stays text
    assert "&lt;b&gt;" in tip_text("Mutes <b>.", colors, ["<b>"])
