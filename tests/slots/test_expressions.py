"""
The conditions: their grammar, their values, and the errors that say where.
"""

from xtouch_daemon.slots.expressions import And, Name, Not, Or, parse


def test_and_binds_tighter_than_or_and_not_tighter_than_both():
    condition = parse("a or b and not c")
    assert condition.expr == Or((Name("a", 0), And((Name("b", 5), Not(Name("c", 15))))))
    assert condition.holds({"a": False, "b": True, "c": False}, lambda target: False)
    assert not condition.holds({"a": False, "b": True, "c": True}, lambda target: False)
    assert parse("(a or b) and c").holds({"a": True, "b": False, "c": False}, lambda target: False) is False


def test_present_asks_about_the_candidate_or_a_named_one():
    condition = parse("gaming and present or present(buds)")
    asked: list[str | None] = []

    def present(target: str | None) -> bool:
        asked.append(target)
        return target == "buds"

    assert condition.holds({"gaming": True}, present)
    assert asked == [None, "buds"]
    assert condition.states == {"gaming"}
    assert condition.presence == {None, "buds"}
    assert condition.explain({"gaming": True}, present) == "gaming is on, present: no, present(buds): yes"
