"""The volume bar's numbers: a drag from where it started, the detent at the notch, steps that meet it."""

import pytest

from xtouch_daemon.gui.domain.volume import Range, balance_text

VOLUME = Range(0, 150, 100)
BALANCE = Range(-100, 100, 0)


@pytest.mark.parametrize(
    ("start", "moved", "fine", "expected"),
    [
        (72, 0, False, 72),  # a click alone changes nothing
        (72, 30, False, 87),  # 30 px of 300 is a tenth of 150 %
        (72, 54, False, 100),  # 99 %: within the detent of 100 %
        (72, 54, True, 77),  # Shift: five times finer, no detent
        (72, -1000, False, 0),
        (72, 1000, False, 150),
    ],
)
def test_a_drag_moves_the_volume_by_how_far_the_mouse_went(start: int, moved: float, fine: bool, expected: int):
    assert VOLUME.dragged(start, moved, 300, fine) == expected


def test_a_bar_of_a_group_shows_more_than_it_takes_and_a_drag_follows_what_it_shows():
    channel = Range(20, 100, 100, 0, 150)  # takes 20 to 100 %, shows 0 to 150 % as the others of its group

    assert channel.shown == (0, 150)
    assert channel.dragged(50, 30, 300) == 65  # 30 px of 300 is a tenth of the 150 % shown
    assert (channel.dragged(50, 1000, 300), channel.dragged(50, -1000, 300)) == (100, 20)
    assert channel.ticks() == [0, 25, 50, 75, 100, 125, 150]
    assert Range(0, 150, 100, 0, 100).shown == (0, 150)  # never less than it takes


def test_a_drag_on_a_bar_without_width_changes_nothing():
    assert VOLUME.dragged(72, 50, 0) == 72


@pytest.mark.parametrize(
    ("value", "steps", "step", "expected"),
    [
        (72, 1, 5, 75),
        (72, -1, 5, 70),
        (75, 1, 5, 80),
        (97, 1, 5, 100),
        (72, 3, 1, 75),
        (72, -1, 10, 70),
        (148, 2, 5, 150),
        (3, -1, 5, 0),
        (72, 0, 5, 72),
    ],
)
def test_a_step_goes_to_the_next_multiple_of_the_step(value: int, steps: int, step: int, expected: int):
    assert VOLUME.stepped(value, steps, step) == expected


def test_a_balance_snaps_to_the_middle_and_says_its_side():
    assert BALANCE.dragged(-30, 31, 200) == 0
    assert BALANCE.stepped(-3, 1, 5) == 0
    assert [balance_text(v) for v in (0, -20, 35)] == ["Centered", "20 % left", "35 % right"]


def test_the_ticks_are_every_quarter_of_100_percent_from_the_notch():
    assert VOLUME.ticks() == [0, 25, 50, 75, 100, 125, 150]
    assert BALANCE.ticks() == [-100, -75, -50, -25, 0, 25, 50, 75, 100]
