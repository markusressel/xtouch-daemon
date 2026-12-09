import shlex

import pytest

from xtouch_daemon.gui.domain.commands import Problem, command_text, offers, partial_length, problem_of, tokens


@pytest.mark.parametrize(
    "value",
    [["notify-send", "Volume {value}"], ["echo", "", "it's", 'say "hi"', "a\\b"], ["sysctrl", "-d", "{target}"]],
)
def test_a_list_becomes_a_line_that_splits_back_into_it(value: list[str]):
    assert shlex.split(command_text(value)) == value


def test_a_line_keeps_how_it_is_written():
    assert command_text("sysctrl  -d {target}") == "sysctrl  -d {target}"
    assert command_text(["sysctrl", "-d", "{target}"]) == "sysctrl -d {target}"
    assert command_text(None) == ""


def test_the_program_the_placeholders_and_the_quotes_are_colored():
    found = {(token.kind, token.start, token.length) for token in tokens("notify-send 'Volume {value}' -t 5")}
    assert found == {("program", 0, 11), ("quote", 12, 1), ("quote", 27, 1), ("placeholder", 20, 7)}
    # a quoted program is one word up to its closing quote
    assert tokens('"my prog" x')[0].length == 9
    assert tokens("") == []


def test_what_is_wrong_is_underlined():
    assert problem_of("echo 'hi", ("value",)) == Problem(5, 3, "the quote ' is not closed")
    assert problem_of('echo "a \\" b"', ()) is None
    assert problem_of("show {value}", ("target",)) == Problem(
        5, 7, "{value} is not for this program (it takes: {target})"
    )
    # braces that are no placeholder of ours are the program's business
    assert problem_of("awk '{print $1}' {other}", ()) is None


def test_a_brace_offers_the_placeholders_that_fit():
    assert offers(("value", "target"), "x {", 3) == ["{value}", "{target}"]
    assert offers(("value", "target"), "x {ta", 5) == ["{target}"]
    assert offers(("value",), "x {value} y", 11) == []
    assert partial_length("x {ta", 5) == 3
    assert partial_length("x y", 3) == 0
