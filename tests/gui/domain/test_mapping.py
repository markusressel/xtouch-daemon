"""The rows of names and numbers (`[boost] outputs`) and what they write into the file."""

from xtouch_daemon.gui.domain import mapping


def test_rows_write_each_name_once_and_leave_out_what_is_not_complete():
    rows = [
        {"name": "speakers", "number": 6},
        {"name": "", "number": 3},
        {"name": " headphones ", "number": 2.5},
        {"name": "speakers", "number": 9},
        {"name": "mic", "number": None},
    ]
    assert mapping.written(rows) == {"speakers": 6, "headphones": 2.5}
    assert mapping.duplicates(rows) == [False, False, False, True, False]
    assert mapping.written([{"name": "", "number": 0}]) is None


def test_the_draft_stays_while_it_writes_what_the_file_has():
    file = {"speakers": 6}
    # a new row without a name: the file is the same, the row stays
    draft = mapping.added(mapping.rows_of(file), 0)
    assert mapping.synced(draft, mapping.written(draft)) == draft
    # an undo changed the file: its rows win
    assert mapping.synced(draft, {"headphones": 2}) == [{"name": "headphones", "number": 2}]
    assert mapping.synced([], None) == []


def test_put_and_remove_change_one_row():
    rows = mapping.rows_of({"a": 1, "b": 2})
    assert mapping.written(mapping.put(rows, 1, "number", 5)) == {"a": 1, "b": 5}
    assert mapping.written(mapping.removed(rows, 0)) == {"b": 2}
    assert mapping.written(mapping.removed(rows, 0) and mapping.removed(mapping.removed(rows, 0), 0)) is None
