"""
The text of a GitHub release, from the section of its version in CHANGELOG.md (see RELEASING.md).

`CHANGELOG.md` stays as Keep a Changelog wants it; the release gets more:

- an icon before each heading (`### ✨ Added`),
- paragraphs and entries on one line each: GitHub breaks the text of a release at every line break, so the lines the
  changelog wraps at 120 characters would end mid-sentence,
- links that work outside the repository: a page of `docs/` goes to the documentation site of the version, another
  file of the repository to the file at the tag,
- the definitions of the references to pull requests (`[#163]`) that the section uses,
- a footer: how to install or update, the documentation of the version, the changes since the version before, and
  the list of every pull request (GitHub's own release notes, `--pull-requests`), folded away.

    uv run python scripts/release_notes.py 0.10.0 [--pull-requests FILE] > notes.md
"""

import argparse
import re
import sys
from pathlib import Path

REPO = "https://github.com/markusressel/xtouch-daemon"
SITE = "https://markusressel.github.io/xtouch-daemon"
ICONS = {
    "Added": "✨",
    "Changed": "🔧",
    "Deprecated": "⚠️",
    "Removed": "🗑️",
    "Fixed": "🐛",
    "Security": "🔒",
}
INSTALL = (
    "**Install or update:** `yay -Syu xtouch-daemon-bin xtouch-daemon-gui-bin` from the AUR, or the tarballs below "
    f"([how]({SITE}/{{version}}/getting-started/install/))."
)

_VERSION_HEADING = re.compile(r"^## \[([^\]]+)\]", re.MULTILINE)
_LINK = re.compile(r"\]\((?!https?://|mailto:|#)([^)\s]+)\)")
_PULL_REFERENCE = re.compile(r"\[#(\d+)\](?!\(|:)")


def versions(changelog: str) -> list[str]:
    """The versions of the changelog, newest first, without `Unreleased`."""
    return [version for version in _VERSION_HEADING.findall(changelog) if version != "Unreleased"]


def section(changelog: str, version: str) -> str:
    """The text under the heading of `version`, up to the next version or the links at the end."""
    match = re.search(rf"^## \[{re.escape(version)}\][^\n]*\n", changelog, re.MULTILINE)
    if match is None:
        raise SystemExit(f"error: CHANGELOG.md has no section for {version}")
    rest = changelog[match.end() :]
    end = re.search(r"^## \[|^\[[^\]]+\]: ", rest, re.MULTILINE)
    return (rest[: end.start()] if end else rest).strip("\n")


def with_icons(text: str) -> str:
    def icon(match: re.Match[str]) -> str:
        kind = match.group(1)
        return f"### {ICONS[kind]} {kind}" if kind in ICONS else match.group(0)

    return re.sub(r"^### (\w+)$", icon, text, flags=re.MULTILINE)


def unwrapped(text: str) -> str:
    """The text with each paragraph and entry on one line (not inside a fenced code block)."""
    lines: list[str] = []
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            lines.append(line)
            continue
        previous = lines[-1] if lines else ""
        joins = (
            not fenced
            and previous.strip()
            and not previous.startswith(("#", "<", "|"))
            and line.strip()
            and not line.lstrip().startswith(("- ", "* ", "#", "<", "|", "```"))
            and not (line == line.lstrip() and previous.startswith("- "))
        )
        if joins:
            lines[-1] = f"{previous} {line.strip()}"
        else:
            lines.append(line)
    return "\n".join(lines)


def absolute(target: str, version: str) -> str:
    """A link of the changelog (relative to the repository) as one that works in a release."""
    path, _, anchor = target.partition("#")
    fragment = f"#{anchor}" if anchor else ""
    if path.startswith("docs/") and path.endswith(".md"):
        page = path.removeprefix("docs/").removesuffix(".md")
        page = page.removesuffix("index").rstrip("/")
        return f"{SITE}/{version}/{page + '/' if page else ''}{fragment}"
    return f"{REPO}/blob/{version}/{path}{fragment}"


def with_absolute_links(text: str, version: str) -> str:
    return _LINK.sub(lambda match: f"]({absolute(match.group(1), version)})", text)


def pull_definitions(text: str) -> str:
    """The definitions of the references to pull requests in `text`, in the order of their numbers."""
    numbers = sorted({int(number) for number in _PULL_REFERENCE.findall(text)})
    return "\n".join(f"[#{number}]: {REPO}/pull/{number}" for number in numbers)


def pull_request_list(generated: str) -> str:
    """The list of GitHub's generated release notes, without its headings and its own link to the changes."""
    lines = [line for line in generated.splitlines() if line.strip() and not line.startswith(("#", "**Full"))]
    return "\n".join(lines)


def notes(changelog: str, version: str, pull_requests: str | None = None) -> str:
    text = with_absolute_links(with_icons(unwrapped(section(changelog, version))), version)
    footer = ["---", "", INSTALL.format(version=version), ""]
    links = [f"**Documentation:** {SITE}/{version}/"]
    known = versions(changelog)
    if version in known and known.index(version) + 1 < len(known):
        before = known[known.index(version) + 1]
        links.append(f"**Changes since {before}:** {REPO}/compare/{before}...{version}")
    footer += [" · ".join(links)]
    if pull_requests and (listed := pull_request_list(pull_requests)):
        footer += ["", "<details>", "<summary>All pull requests</summary>", "", listed, "", "</details>"]
    parts = [text, "\n".join(footer)]
    if definitions := pull_definitions(text):
        parts.append(definitions)
    return "\n\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="The text of a GitHub release, from CHANGELOG.md.")
    parser.add_argument("version")
    parser.add_argument("--changelog", type=Path, default=Path("CHANGELOG.md"))
    parser.add_argument(
        "--pull-requests", type=Path, help="GitHub's generated release notes (gh api .../releases/generate-notes)"
    )
    args = parser.parse_args()
    generated = args.pull_requests.read_text() if args.pull_requests else None
    sys.stdout.write(notes(args.changelog.read_text(), args.version, generated))


if __name__ == "__main__":
    main()
