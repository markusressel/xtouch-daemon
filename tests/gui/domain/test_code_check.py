"""Whether the window runs older code than is installed, or than the daemon that takes the file it can't."""

import dataclasses

from xtouch_daemon.gui.domain.code_check import Codes, gui_outdated
from xtouch_daemon.live.messages import Snapshot, text_hash

FILE = '[slots]\n1 = "speaker"\n'


def snapshot(code: str | None = None, taken: str | None = None) -> Snapshot:
    return Snapshot("abc", True, True, None, (), daemon_version="0.3.0", daemon_code=code, file_taken=taken)


def test_after_an_upgrade_of_the_package_the_window_asks_to_be_opened_again():
    installed = ["0.3.0"]
    codes = Codes("0.3.0", lambda: installed[0], checkout=False)

    assert gui_outdated(codes, None, FILE, problems=False) == ""

    # also while the daemon still runs the version before
    installed[0] = "0.4.0"
    assert gui_outdated(codes, snapshot("0.3.0"), FILE, problems=False) == (
        "This window runs version 0.3.0, 0.4.0 is installed. Close the GUI and open it again."
    )


def test_a_checkout_is_hashed_only_while_the_daemon_runs_other_code_once_for_each():
    hashed: list[str] = []

    def installed() -> str:
        hashed.append("now")
        return "0.3.0+bbbbbbbbbbbb"

    codes = Codes("0.3.0+aaaaaaaaaaaa", installed, checkout=True)

    # the daemon runs the code of the window, or does not tell it yet
    assert gui_outdated(codes, snapshot("0.3.0+aaaaaaaaaaaa"), FILE, problems=False) == ""
    assert gui_outdated(codes, snapshot(None), FILE, problems=False) == ""
    assert hashed == []

    # the daemon started again on a changed checkout
    for _ in range(3):
        assert gui_outdated(codes, snapshot("0.3.0+bbbbbbbbbbbb"), FILE, problems=False) == (
            "This window runs older code than the checkout it started from. Close the GUI and open it again."
        )
    assert hashed == ["now"]


def test_problems_in_a_file_the_daemon_took_are_older_code_of_the_window():
    codes = Codes("0.3.0", lambda: "0.3.0", checkout=False)
    taken = snapshot("0.3.0", text_hash(FILE))

    assert gui_outdated(codes, taken, FILE, problems=True).startswith(
        "The daemon runs this file, but this window finds problems in it"
    )
    # the daemon kept the file before (it has errors for it too), or the window shows changes of its own
    assert gui_outdated(codes, dataclasses.replace(taken, file_taken=text_hash("before")), FILE, problems=True) == ""
    assert gui_outdated(codes, taken, None, problems=True) == ""
