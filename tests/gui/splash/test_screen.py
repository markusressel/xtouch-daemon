"""
The process of the splash screen: where it shows, and `show` on its strips.
"""

import pytest

from xtouch_daemon.gui.splash import screen

LEFT = ((0, 0, 3840, 2160), False)
RIGHT = ((3840, 0, 3840, 2160), True)


@pytest.mark.parametrize(
    ("monitors", "pointer", "at"),
    [
        ([LEFT, RIGHT], (100, 100), (1620, 910)),
        ([LEFT, RIGHT], (5000, 100), (5460, 910)),
        # the pointer on none of them: the primary one
        ([LEFT, RIGHT], (9000, 100), (5460, 910)),
        # no monitors known: the middle of the whole screen
        ([], (100, 100), (3540, 910)),
    ],
)
def test_the_splash_screen_shows_on_the_monitor_under_the_pointer(
    monitors: list[tuple[screen.Area, bool]], pointer: tuple[int, int], at: tuple[int, int]
) -> None:
    assert screen.place((600, 340), monitors, pointer, (0, 0, 7680, 2160)) == (*at, 600, 340)


def test_the_strips_play_show_from_dark_to_how_they_end() -> None:
    show = screen.Show()

    first = show.looks(0.0)
    last = show.looks(show.duration + 5)

    # the first strip lights up at once, white; the others wait for their turn
    assert first[0].lcd == "lcd-white"
    assert first[1:] == [screen.Look(None, None, (), 0.0)] * 7
    assert [(look.lcd, look.fader) for look in last] == [(f"lcd-{color}", fader) for color, fader, _, _ in screen.ENDS]
