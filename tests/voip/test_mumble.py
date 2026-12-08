import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest

from xtouch_daemon.voip import mumble


@pytest.fixture(autouse=True)
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home, share directories and a PATH of its own: what the tests put there, nothing of this machine."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(mumble, "SHARE_DIRS", (tmp_path / "usr" / "share" / "xtouch-daemon",))
    monkeypatch.setattr(mumble, "FLATPAK_SYSTEM", tmp_path / "var" / "lib" / "flatpak")
    monkeypatch.setattr(mumble, "SOURCE_DIR", tmp_path / "src")
    monkeypatch.setattr(mumble.shutil, "which", lambda name: None)
    return tmp_path


def touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


def programs(monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
    monkeypatch.setattr(mumble.shutil, "which", lambda name: f"/usr/bin/{name}" if name in names else None)


def test_the_setup_tells_what_there_is_to_build_and_install(machine: Path, monkeypatch: pytest.MonkeyPatch):
    assert mumble.setup() == mumble.Setup(bundle=None, buildable=False, installed=None, mumble=False)
    assert not mumble.setup().installable
    touch(machine / "src" / "CMakeLists.txt")
    programs(monkeypatch, "cmake", "cc", "mumble")
    found = mumble.setup()
    assert found.buildable
    assert found.mumble
    assert found.installable
    programs(monkeypatch, "cmake", "mumble")
    assert not mumble.can_build()


class Runs(list[list[str]]):
    """The commands `subprocess.run` was given, answered with `returncode` and `output` (stderr)."""

    def __init__(self, returncode: int = 0, output: str = "", makes: Path | None = None):
        super().__init__()
        self.returncode = returncode
        self.output = output
        self.makes = makes

    def __call__(self, command: list[str], **options: Any) -> subprocess.CompletedProcess[str]:
        self.append(command)
        if self.makes is not None and command[1] == "--build":
            touch(self.makes)
        return subprocess.CompletedProcess(command, self.returncode, "", self.output)


def test_a_build_needs_the_sources_and_says_why_it_failed(machine: Path, monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(mumble.MumbleError, match="needs its sources"):
        mumble.build()
    touch(machine / "src" / "CMakeLists.txt")
    programs(monkeypatch, "cmake", "gcc")
    bundle = machine / "src" / "build" / mumble.BUNDLE_NAME
    runs = Runs(makes=bundle)
    monkeypatch.setattr(mumble.subprocess, "run", runs)
    assert mumble.build() == bundle
    assert runs[1] == ["cmake", "--build", str(machine / "src" / "build")]

    bundle.unlink()
    monkeypatch.setattr(mumble.subprocess, "run", Runs())
    with pytest.raises(mumble.MumbleError, match="The build made no"):
        mumble.build()
    monkeypatch.setattr(mumble.subprocess, "run", Runs(1, "CMake Error: no compiler\nConfiguring incomplete\n"))
    with pytest.raises(mumble.MumbleError, match="cmake -S failed: Configuring incomplete"):
        mumble.build()
    monkeypatch.setattr(mumble.subprocess, "run", Runs(2))
    with pytest.raises(mumble.MumbleError, match="cmake -S failed: 2"):
        mumble.build()


def bundle_at(path: Path, library: bytes | None = b"plugin") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.xml", "<bundle/>")
        if library is not None:
            archive.writestr(mumble.LIBRARY_NAME, library)
    return path


def test_install_copies_the_library_and_builds_first_without_a_bundle(machine: Path, monkeypatch: pytest.MonkeyPatch):
    bundle_at(machine / "usr" / "share" / "xtouch-daemon" / mumble.BUNDLE_NAME, b"v1")
    with pytest.raises(mumble.MumbleError, match="Mumble is not installed"):
        mumble.install()
    programs(monkeypatch, "mumble")
    message = mumble.install()
    assert "Reload plugins" in message
    installed = mumble.plugin_dirs()[0] / mumble.LIBRARY_NAME
    assert installed.read_bytes() == b"v1"
    assert installed.stat().st_mode & 0o777 == 0o644
    # replaced as a whole, nothing left over
    assert [path.name for path in installed.parent.iterdir()] == [mumble.LIBRARY_NAME]
    assert mumble.setup().current is True

    # without a bundle, or asked to: built first
    built = machine / "src" / "build" / mumble.BUNDLE_NAME
    bundle_at(built, b"v2")
    assert mumble.setup().current is False  # the built one comes first, Mumble has the other one
    monkeypatch.setattr(mumble, "build", lambda: bundle_at(built, b"v2"))
    mumble.install(rebuild=True)
    assert installed.read_bytes() == b"v2"
    assert mumble.setup().current is True
