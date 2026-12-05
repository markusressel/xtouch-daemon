"""Which code a program runs: an installed package by its version, a git checkout also by a hash of its source."""

from pathlib import Path

from xtouch_daemon.system.code import code_of


def test_a_checkout_is_its_version_and_a_hash_of_its_source_an_installed_package_its_version(tmp_path: Path):
    package = tmp_path / "src" / "xtouch_daemon"
    package.mkdir(parents=True)
    (package / "strip.py").write_text("VOLUME = 1\n")

    assert code_of("0.3.0", package) == "0.3.0"

    (tmp_path / ".git").mkdir()
    before = code_of("0.3.0", package)
    assert before.startswith("0.3.0+")
    assert code_of("0.3.0", package) == before

    (package / "strip.py").write_text("VOLUME = 2\n")
    assert code_of("0.3.0", package) != before
