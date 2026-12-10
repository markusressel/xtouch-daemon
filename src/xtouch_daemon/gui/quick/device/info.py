"""
The info bar under the strips of the device: for each strip what holds its slot (a chip), the timer that runs for it
(a bar) and what the slot shows once that goes. `info_cells` makes the cells from the slots the drawing shows.
"""

from xtouch_daemon.gui.domain.holds import chip, countdown, hold_tip, seconds_text
from xtouch_daemon.hardware import protocol
from xtouch_daemon.live.messages import SlotsState, SlotView


def empty_cell() -> dict[str, object]:
    """A cell that shows nothing (every key QML reads is there)."""
    return {
        "shown": False,
        "icon": "",
        "word": "",
        "tip": "",
        "timer": False,
        "towards": False,
        "done": 0.0,
        "left": 0.0,
        "leftText": "",
        "until": 0.0,
        "then": "",
    }


def info_cell(view: SlotView | None, now: float) -> dict[str, object]:
    """The cell of a slot at `now` (a Unix time); `view` None for a slot the daemon tells nothing of."""
    cell = empty_cell()
    if view is None:
        return cell
    hold = view.hold
    icon, word = chip(hold)
    pending = hold.pending if hold is not None else None
    timer = countdown(pending, now)
    then = f"then: {view.then}" if view.then else ""
    if not (icon or word or timer or then):
        return cell
    cell.update(shown=True, icon=icon, word=word, tip=hold_tip(hold, now), then=then)
    if timer is not None and pending is not None:
        cell.update(
            timer=True,
            towards=timer.towards,
            done=timer.done,
            left=timer.left,
            leftText=seconds_text(timer.left),
            until=pending.until,
        )
    return cell


def info_cells(slots: SlotsState | None, now: float) -> list[dict[str, object]]:
    """One cell per strip (strip i shows slot i + 1), all empty without slots."""
    views = {view.slot: view for view in slots.slots} if slots is not None else {}
    return [info_cell(views.get(index + 1), now) for index in range(protocol.STRIPS)]
