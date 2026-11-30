"""
The popovers of the bar over the drawing in Qt Quick (`DevicePanel.live_details`, `modesDetails`): what the pills say,
the modes and states the daemon reports, and the buttons in them.
"""

from pytestqt.qtbot import QtBot

from tests.gui.quick.conftest import MakeUi
from tests.gui.quick.device_support import device_of, live_ui
from tests.support.gui import FakeLiveDaemon
from xtouch_daemon.gui.quick.details import Details
from xtouch_daemon.live.messages import SetMode, SlotsState, SlotView, StateView


def state(name: str, value: bool, mode: bool, source: str | None = None, override: str = "auto") -> StateView:
    return StateView(name, value, mode, None, source, override)


def slots(mode: str = "default", pick: str | None = None) -> SlotsState:
    states = (
        state("gaming", mode == "gaming", True, "game runs" if mode == "gaming" else None),
        state("call", True, False, "mumble runs", "off"),
        state("music", False, False),
    )
    return SlotsState(mode, pick, (SlotView(1, 0, "game", None, None, ()),), states, {})


def opened(details: Details) -> Details:
    """`details` as the popover builds it when it opens."""
    details.refresh()
    return details


def test_the_modes_popover_lists_the_modes_and_the_states(
    qtbot: QtBot, make_ui: MakeUi, live_daemon: FakeLiveDaemon
) -> None:
    ui = live_ui(make_ui, live_daemon, qtbot, slots=slots())
    device = device_of(ui)
    ui.wait_until(lambda: device.modeStatus["shown"])

    details = opened(device.modes_details)

    assert details.heading == "Mode and states"
    assert details.intro
    mode, group, call, music = details.entries
    assert mode["title"] == "Mode"
    assert mode["text"] == "The rules pick it."
    assert mode["actions"] == ["Pick gaming"]
    assert group["title"] == "States"
    assert (call["title"], call["status"]) == ("call", "on")
    assert call["text"] == "Mumble runs. Overridden: off."
    assert (music["status"], music["text"]) == ("off", "None of its sources is on.")

    details.run(0, 0)
    ui.wait_until(lambda: SetMode("gaming") in live_daemon.requests)


def test_a_mode_picked_by_hand_goes_back_to_the_rules(
    qtbot: QtBot, make_ui: MakeUi, live_daemon: FakeLiveDaemon
) -> None:
    ui = live_ui(make_ui, live_daemon, qtbot, slots=slots("gaming", "gaming"))
    device = device_of(ui)
    ui.wait_until(lambda: device.modeStatus["shown"])

    details = opened(device.modes_details)
    (mode, *_rest) = details.entries

    assert mode["text"] == "Picked by hand, until the rules want another one."
    assert mode["actions"] == ["Pick no mode", "Back to the rules"]
    details.run(0, 1)
    ui.wait_until(lambda: SetMode("auto") in live_daemon.requests)
