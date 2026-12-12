"""The boosts the mixer writes: what a change does to `[boost]`, and the file with its comments."""

from pathlib import Path

from xtouch_daemon.audio.model import Direction
from xtouch_daemon.gui.domain.boost_file import changed, decibels_of, read, write

BUDS = ("bluez_output.buds", "Buds")
OTHER = ("bluez_output.other", "Other")


def test_a_change_takes_the_key_of_the_device_a_wildcard_of_it_alone_or_a_new_key() -> None:
    # nothing names it: a key of its own; 0 then is nothing to write
    assert changed({}, *BUDS, [], 4) == {"bluez_output.buds": 4}
    assert changed({}, *BUDS, [], 0) == {}
    # its own key, also below a wildcard
    keys = {"bluez_output.*": 3.0, "bluez_output.buds": 6.0}
    assert changed(keys, *BUDS, [OTHER], 8) == {"bluez_output.*": 3.0, "bluez_output.buds": 8}
    # a wildcard that names it alone
    assert changed({"bluez_output.*": 3.0}, *BUDS, [("alsa_output.speaker", "Speaker")], 5) == {"bluez_output.*": 5}
    assert changed({"bluez_output.*": 3.0}, *BUDS, [], 0) == {}
    # a wildcard of other devices too: a key of its own, which wins; 0 overrides the wildcard for it
    assert changed({"bluez_output.*": 3.0}, *BUDS, [OTHER], 5) == {"bluez_output.*": 3.0, "bluez_output.buds": 5}
    assert changed({"bluez_output.*": 3.0}, *BUDS, [OTHER], 0) == {"bluez_output.*": 3.0, "bluez_output.buds": 0}
    assert decibels_of({"bluez_output.*": 3.0, "bluez_output.buds": 0}, *BUDS) == 0
    # its own key at 0 goes, unless a wildcard would take over
    assert changed({"bluez_output.buds": 6.0}, *BUDS, [], 0) == {}
    assert changed({"bluez_output.*": 3.0, "bluez_output.buds": 6.0}, *BUDS, [OTHER], 0) == {
        "bluez_output.*": 3.0,
        "bluez_output.buds": 0,
    }


def test_a_change_is_written_into_the_file_with_its_comments(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text('# my file\n[behavior]\nmax_volume = 150  # loud\n\n[boost.inputs]\n"mic" = 6\n')

    write(path, [(Direction.OUTPUT, *BUDS, (), 4), (Direction.INPUT, "mic", "Mic", (), 0)])

    text = path.read_text()
    assert "# my file" in text
    assert "max_volume = 150  # loud" in text
    assert read(path) == {Direction.OUTPUT: {"bluez_output.buds": 4.0}, Direction.INPUT: {}}
