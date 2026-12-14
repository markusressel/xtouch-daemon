"""The text of a GitHub release from CHANGELOG.md (scripts/release_notes.py)."""

import importlib.util
from pathlib import Path

PATH = Path(__file__).resolve().parents[2] / "scripts" / "release_notes.py"
_spec = importlib.util.spec_from_file_location("release_notes", PATH)
assert _spec is not None
assert _spec.loader is not None
release_notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_notes)

CHANGELOG = """# Changelog

## [Unreleased]

## [0.2.0] - 2026-12-14

Meters in time with the ear.

### Added

- **Meter smoothing.** See [Meter smoothing](docs/configuration/behavior.md#meter-smoothing) and
  [Channels](docs/configuration/channels/index.md), [Releasing](RELEASING.md). ([#163], [#12])

### Fixed

- **A fix.** ([#12])

## [0.1.0] - 2026-11-18

### Added

- **The start.**

[Unreleased]: https://github.com/markusressel/xtouch-daemon/compare/0.2.0...HEAD
[#12]: https://github.com/markusressel/xtouch-daemon/pull/12
"""

GENERATED = """## What's Changed
* Meters in time by @someone in https://github.com/markusressel/xtouch-daemon/pull/163

**Full Changelog**: https://github.com/markusressel/xtouch-daemon/compare/0.1.0...0.2.0
"""


def test_a_release_gets_icons_links_that_work_outside_the_repository_and_its_pull_requests():
    text = release_notes.notes(CHANGELOG, "0.2.0", GENERATED)
    site, repo = release_notes.SITE, release_notes.REPO
    assert text.startswith("Meters in time with the ear.\n\n### ✨ Added\n")
    assert "### 🐛 Fixed" in text
    # a page of the docs: the site of the version; another file: the file at the tag
    assert f"]({site}/0.2.0/configuration/behavior/#meter-smoothing)" in text
    assert f"]({site}/0.2.0/configuration/channels/)" in text
    assert f"]({repo}/blob/0.2.0/RELEASING.md)" in text
    # the references it uses, once each
    assert text.count(f"[#12]: {repo}/pull/12") == 1
    assert f"[#163]: {repo}/pull/163" in text
    assert f"{repo}/compare/0.1.0...0.2.0" in text
    assert "* Meters in time by @someone" in text
    assert "What's Changed" not in text
    assert "Full Changelog" not in text
    # GitHub breaks a release at every line break: an entry is one line
    assert "- **Meter smoothing.** See [Meter smoothing](" in text
    assert f"behavior/#meter-smoothing) and [Channels]({site}" in text


def test_the_first_release_has_no_changes_since_another():
    text = release_notes.notes(CHANGELOG, "0.1.0")
    assert "### ✨ Added\n\n- **The start.**" in text
    assert "Changes since" not in text
    assert "<details>" not in text
