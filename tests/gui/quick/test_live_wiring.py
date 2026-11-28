"""
What the shell gives the pages from the live view of the daemon: each snapshot, the places of the preview, the
situation of Simulate, and what the forms reach (one owner of the live plumbing: the drawing only reads it).
"""

from tests.gui.quick.conftest import MakeUi
from tests.gui.quick.device_support import device_of, live_ui
from tests.gui.quick.slots_helpers import model_rows, page
from tests.gui.quick.test_device_popovers import slots
from tests.support.gui import FakeLiveDaemon, strip_state
from xtouch_daemon.gui.domain.live_preview import Place
from xtouch_daemon.gui.quick.forms.context import forms_of
from xtouch_daemon.gui.quick.pages.settings import SettingsPage
from xtouch_daemon.gui.quick.pages.states import StatesPage
from xtouch_daemon.live.messages import SetMode, SlotsState, SlotView, StateView, TwinView


def test_the_drawing_and_the_window_share_one_live_view(make_ui: MakeUi) -> None:
    ui = make_ui()
    shell = ui.app.shell
    device = device_of(ui)

    assert not hasattr(device, "live")
    assert device.shell is shell
    assert device.device_test.live is shell.live
    assert [shell.live_preview.place, shell.hosting.hosted, shell.hosting.trying] == [Place.GUI, None, None]


def test_every_snapshot_reaches_the_pages_and_the_forms(
    make_ui: MakeUi, live_daemon: FakeLiveDaemon, qtbot: object
) -> None:
    ui = live_ui(make_ui, live_daemon, qtbot, slots=slots())
    shell = ui.app.shell

    # the page Slots reaches the snapshot, the twin and the daemon through the shell's live view
    told = shell.live.snapshot
    assert told is not None
    assert page(ui).live.snapshot() is told
    assert page(ui).live.request == shell.live.send
    assert page(ui).live.shows_twin() == shell.live_preview.in_gui
    assert page(ui).live.audio() is shell.sound.audio
    # ... and showed it: it knows what the daemon shows
    assert page(ui).shown_live is not None
    # the page Settings shows the connection of the daemon
    settings = ui.app.settings
    assert isinstance(settings, SettingsPage)
    assert settings.snapshot is told
    # the forms read the same snapshot, and send through the same connection
    context = forms_of(ui.app)
    assert context.snapshot() is told
    assert context.known() == shell.live.known
    context.send(SetMode("gaming"))
    ui.wait_until(lambda: SetMode("gaming") in live_daemon.requests)


def test_the_note_of_simulate_follows_the_place_of_the_preview(make_ui: MakeUi) -> None:
    ui = make_ui(find_daemon=lambda: None)
    shell = ui.app.shell

    assert page(ui).deviceNote == shell.place_text()
    assert shell.place_text().startswith("Nowhere: ")
    shell.setPlace("off")
    assert page(ui).deviceNote == shell.place_text()


def test_the_situation_of_simulate_reaches_the_preview(
    make_ui: MakeUi, live_daemon: FakeLiveDaemon, qtbot: object
) -> None:
    ui = live_ui(make_ui, live_daemon, qtbot, slots=slots())
    shell = ui.app.shell
    assert shell.live_preview.situation is None

    page(ui).toggleSimulate(True)

    assert shell.live_preview.situation == page(ui).what_if
    assert shell.live_preview.situation is not None
    page(ui).toggleSimulate(False)
    assert shell.live_preview.situation is None


def test_the_page_states_shows_what_the_daemon_tells(
    make_ui: MakeUi, live_daemon: FakeLiveDaemon, qtbot: object
) -> None:
    history = ((1_000.0, True), (2_000.0, False))
    told = SlotsState(
        "default",
        None,
        (),
        (StateView("call", False, False, "2026-11-28T10:00:00", None, "auto", history),),
        {},
    )
    ui = live_ui(make_ui, live_daemon, qtbot, slots=told)
    shell = ui.app.shell
    ui.app.showPage("states")
    ui.settle()
    states = ui.app.states
    assert isinstance(states, StatesPage)

    # the page reads and sends through the shell's live view
    assert states.live.snapshot() is shell.live.snapshot
    assert states.live.request == shell.live.send
    assert states.selection == "call"
    assert states.liveInfo["hasHistory"] is True
    assert states.liveInfo["history"] == [[1_000.0, True], [2_000.0, False]]


def test_the_cards_keep_what_the_device_shows_until_the_twin_tells_something(
    make_ui: MakeUi, live_daemon: FakeLiveDaemon, qtbot: object
) -> None:
    ui = live_ui(
        make_ui, live_daemon, qtbot, slots=SlotsState("default", None, (SlotView(1, 1, "b", None, None, ()),), (), {})
    )
    shell = ui.app.shell
    slots = page(ui)
    ui.app.editor.document.set(("slots", "1"), ["a", "b"])
    ui.app.editor.edited()
    ui.settle()

    def shown_row(slot: int = 1) -> int:
        found = [index for index, row in enumerate(model_rows(slots.cards[slot - 1].model)) if row["state"] == "shown"]
        return found[0] if found else -1

    # the changes are previewed in the GUI now, and the twin has not told anything yet: the cards keep the device's
    assert shell.live_preview.in_gui
    assert shell.live.twin is None
    assert shown_row() == 1
    # the twin tells what it shows: the cards follow it
    twin = SlotsState("default", None, (SlotView(1, 0, "a", None, None, ()),), (), {})
    live_daemon.send_twin(TwinView("x", tuple(strip_state() for _ in range(8)), twin))
    ui.wait_until(lambda: shell.live.twin is not None)
    assert shown_row() == 0
