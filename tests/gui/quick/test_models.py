"""KeyedListModel: rows go, come, move and change by their keys, with the fewest moves."""

from typing import Any

from xtouch_daemon.gui.quick.models import KeyedListModel


def rows(keys: str, value: int = 0) -> list[tuple[str, dict[str, Any]]]:
    return [(key, {"value": value}) for key in keys]


def test_a_row_that_changes_its_place_moves_and_the_others_stay():
    model = KeyedListModel()
    moves: list[tuple[Any, ...]] = []
    model.rowsMoved.connect(lambda *args: moves.append(args))
    model.show(rows("abcde"))

    model.show(rows("bcdae"))  # a row moves to another channel
    assert (model.keys(), len(moves)) == (list("bcdae"), 1)

    for keys in ("xbdy", "ydbx", "dbq", "", "qwerty"):
        model.show(rows(keys, len(keys)))
        assert model.rows == rows(keys, len(keys))
