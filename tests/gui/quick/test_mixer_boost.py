"""The boosts the mixer writes: one write once the control rests, never one per step."""

from pathlib import Path

from pytestqt.qtbot import QtBot

from xtouch_daemon.audio.model import Direction
from xtouch_daemon.gui.quick.mixer.boost import BoostWriter


def test_clicks_in_a_row_make_one_write_with_the_last_value(qtbot: QtBot, tmp_path: Path) -> None:
    writes: list[list[tuple[Direction, str, str, tuple[tuple[str, str], ...], float]]] = []
    writer = BoostWriter(
        lambda: tmp_path / "config.toml", delay_ms=500, write=lambda path, changes: writes.append(changes)
    )

    for decibels in (1, 2, 3):
        writer.set(Direction.OUTPUT, "speaker", "Speaker", (), decibels)
        qtbot.wait(20)
    assert writes == []
    assert writer.waiting

    qtbot.waitUntil(lambda: writes != [])
    assert writes == [[(Direction.OUTPUT, "speaker", "Speaker", (), 3)]]
    assert not writer.waiting
