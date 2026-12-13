"""
The measuring tools of the project (docs/development/quality.md): dead code, duplicates and the QML, each against
its baseline, and a compact report of all of them.

    uv run python scripts/quality.py report        # all tools, a compact report (`just quality`)
    uv run python scripts/quality.py check         # the ones CI runs: fails on a finding the baseline lacks
    uv run python scripts/quality.py vulture       # dead code
    uv run python scripts/quality.py duplicates [--update]   # copied code (jscpd, needs npx)
    uv run python scripts/quality.py qml [--update]          # qmllint of Qt 6 (local only)

ruff, import-linter and deptry keep their baselines in pyproject.toml; vulture in quality/vulture_whitelist.py;
jscpd and qmllint in quality/*.json, as counts per pair of files or per file and warning, so that moving code
doesn't break them. `--update` writes the findings of now as the new baseline (after fixing some, or when a
finding is accepted: say why in the commit).
"""

import argparse
import collections
import json
import keyword
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "xtouch_daemon"
QML = SRC / "gui" / "quick" / "qml"
QUALITY = ROOT / "quality"
BUILD = ROOT / ".build" / "quality"
JSCPD = "jscpd@4.3.0"
DUPLICATES_BASELINE = QUALITY / "duplicates-baseline.json"
QML_BASELINE = QUALITY / "qmllint-baseline.json"
QML_NOISE = {"unqualified", "missing-property"}
"""Warnings of qmllint about the objects the Python side gives the QML: it has no types for them, so it can't tell."""
MEASURED = "C90,PLR0913,PLR0915,BLE,PERF"
"""The rules of ruff that measure rather than lint (thresholds in pyproject.toml)."""


def run(args: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False, **kwargs)  # type: ignore[call-overload]


def rel(path: str | Path) -> str:
    return os.path.relpath(Path(path).resolve(), ROOT)


# --- vulture --------------------------------------------------------------------------------------------------------


def qml_names() -> Path:
    """A file that "uses" every name the QML mentions: vulture can't see that the QML calls a slot or a property."""
    names: set[str] = set()
    for path in list(SRC.rglob("*.qml")) + list(SRC.rglob("*.js")):
        found = re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", path.read_text())
        names.update(found)
        # a handler names its signal: `onRowsChanged` and `function onRowsChanged()` handle `rowsChanged`
        names.update(n[2].lower() + n[3:] for n in found if re.match(r"on[A-Z]", n))
    BUILD.mkdir(parents=True, exist_ok=True)
    out = BUILD / "qml_names.py"
    used = sorted(n for n in names if not keyword.iskeyword(n) and not keyword.issoftkeyword(n))
    out.write_text("".join(f"_.{n}\n" for n in used))
    return out


def vulture() -> list[str]:
    """What vulture finds in src/ and scripts/ (tests count as users, but aren't checked)."""
    whitelist = QUALITY / "vulture_whitelist.py"
    result = run(["vulture", "src", "tests", "scripts", str(whitelist), str(qml_names())])
    return [line for line in result.stdout.splitlines() if line.startswith(("src/", "scripts/"))]


# --- jscpd ----------------------------------------------------------------------------------------------------------


def clones() -> tuple[dict[str, int], list[dict[str, object]], dict[str, dict[str, float]]]:
    """The copied code in src/ (Python and QML): counts per pair of files, the clones, the totals per language."""
    npx = shutil.which("npx")
    if npx is None:
        raise SystemExit("duplicates: needs npx (Node.js) for jscpd")
    out = BUILD / "jscpd"
    result = run(
        [npx, "-y", JSCPD, "src", "--formats-exts", "python:py;javascript:qml,js", "--reporters", "json",
         "--output", str(out), "--silent"]
    )  # fmt: skip
    if result.returncode != 0:
        raise SystemExit(f"duplicates: jscpd failed\n{result.stdout}{result.stderr}")
    report = json.loads((out / "jscpd-report.json").read_text())
    pairs: collections.Counter[str] = collections.Counter()
    for clone in report["duplicates"]:
        pairs[" | ".join(sorted((rel(clone["firstFile"]["name"]), rel(clone["secondFile"]["name"]))))] += 1
    formats = {
        ("qml" if name == "javascript" else name): value["total"]
        for name, value in report["statistics"]["formats"].items()
    }
    return dict(sorted(pairs.items())), report["duplicates"], formats


# --- qmllint --------------------------------------------------------------------------------------------------------


def qmllint_binary() -> str | None:
    """The qmllint of Qt 6, if there is one (the PyQt6 wheels don't ship it: CI doesn't run it)."""
    found = [os.environ.get("QMLLINT"), "/usr/lib/qt6/bin/qmllint", shutil.which("qmllint6"), shutil.which("qmllint")]
    for candidate in found:
        if candidate and Path(candidate).exists():
            version = run([candidate, "--version"]).stdout
            if re.search(r"\b6\.\d+", version):
                return candidate
    return None


def qml_findings(binary: str) -> dict[str, int]:
    """qmllint's warnings, counted per file and kind, without the ones about the objects from Python."""
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".json", dir=BUILD) as out:
        files = sorted(str(p) for p in QML.rglob("*.qml"))
        run([binary, "-I", str(QML), "--json", out.name, *files])
        report = json.loads(Path(out.name).read_text())
    counts: collections.Counter[str] = collections.Counter()
    for file in report["files"]:
        for warning in file.get("warnings", []):
            if warning.get("id") not in QML_NOISE:
                counts[f"{rel(file['filename'])} [{warning.get('id')}]"] += 1
    return dict(sorted(counts.items()))


# --- ratchet --------------------------------------------------------------------------------------------------------


def new_against(found: dict[str, int], baseline_file: Path) -> tuple[list[str], list[str]]:
    """What `found` has above its baseline, and the entries of the baseline that are gone or fewer now."""
    baseline: dict[str, int] = json.loads(baseline_file.read_text()) if baseline_file.exists() else {}
    new = [f"{key} ({count} > {baseline.get(key, 0)})" for key, count in found.items() if count > baseline.get(key, 0)]
    fixed = [key for key, count in baseline.items() if found.get(key, 0) < count]
    return new, fixed


def write_baseline(found: dict[str, int], baseline_file: Path) -> None:
    baseline_file.write_text(json.dumps(found, indent=2) + "\n")
    print(f"{rel(baseline_file)}: {sum(found.values())} findings")


def ratchet(name: str, found: dict[str, int], baseline_file: Path, update: bool) -> bool:
    if update:
        write_baseline(found, baseline_file)
        return True
    new, fixed = new_against(found, baseline_file)
    for line in new:
        print(f"{name}: new: {line}")
    if fixed:
        print(f"{name}: {len(fixed)} baseline entries are fixed: run `scripts/quality.py {name} --update`")
    return not new


def cmd_vulture(_: argparse.Namespace) -> bool:
    found = vulture()
    for line in found:
        print(line)
    if found:
        print("vulture: remove the dead code, or add a false positive to quality/vulture_whitelist.py")
    return not found


def cmd_duplicates(args: argparse.Namespace) -> bool:
    pairs, _, _ = clones()
    return ratchet("duplicates", pairs, DUPLICATES_BASELINE, args.update)


def cmd_qml(args: argparse.Namespace) -> bool:
    binary = qmllint_binary()
    if binary is None:
        print("qml: skipped, no qmllint of Qt 6 (e.g. /usr/lib/qt6/bin/qmllint of qt6-declarative; or set QMLLINT)")
        return True
    return ratchet("qml", qml_findings(binary), QML_BASELINE, args.update)


def cmd_check(args: argparse.Namespace) -> bool:
    args.update = False
    ok = cmd_vulture(args)
    return cmd_duplicates(args) and ok


# --- report ---------------------------------------------------------------------------------------------------------


def ruff_measured() -> list[dict[str, object]]:
    """The findings of the measuring rules of ruff in src/ and scripts/, with those of the baseline."""
    result = run(
        ["ruff", "check", "src", "scripts", "--select", MEASURED, "--config", "lint.per-file-ignores = {}",
         "--ignore-noqa", "--exit-zero", "--output-format", "json", "-q"]
    )  # fmt: skip
    return json.loads(result.stdout or "[]")


def complexity(limit: int) -> list[tuple[int, str]]:
    """The most complex functions (mccabe), from 11 up."""
    result = run(
        ["ruff", "check", "src", "scripts", "--select", "C901", "--config", "lint.mccabe.max-complexity = 10",
         "--config", "lint.per-file-ignores = {}", "--ignore-noqa", "--exit-zero", "--output-format", "json", "-q"]
    )  # fmt: skip
    found = []
    for finding in json.loads(result.stdout or "[]"):
        match = re.search(r"`(.+)` is too complex \((\d+)", finding["message"])
        if match:
            where = f"{rel(finding['filename'])}:{finding['location']['row']} {match[1]}"
            found.append((int(match[2]), where))
    return sorted(found, reverse=True)[:limit]


def section(title: str, lines: Sequence[str]) -> None:
    print(f"\n{title}")
    for line in lines:
        print(f"  {line}")


def cmd_report(args: argparse.Namespace) -> bool:
    top = args.top
    measured = ruff_measured()
    by_code = collections.Counter(str(f["code"]) for f in measured)
    section(
        f"ruff, measuring rules ({MEASURED}): {len(measured)} findings, also those a noqa or an ignore allows",
        [", ".join(f"{code} {count}" for code, count in by_code.most_common())]
        + [f"complexity {score:>3}  {where}" for score, where in complexity(top)],
    )

    lint = run(["lint-imports", "--no-cache"])
    contracts = re.findall(r"(\d+) kept, (\d+) broken", lint.stdout)
    kept, broken = contracts[-1] if contracts else ("?", "?")
    section(f"import-linter: {kept} contracts kept, {broken} broken", [])

    deptry = run(["deptry", "src", "--no-ansi"])
    issues = re.search(r"Found (\d+) dependency issues", deptry.stdout + deptry.stderr)
    section(f"deptry: {issues[1] if issues else 0} dependency issues", [])

    dead = vulture()
    section(f"vulture: {len(dead)} findings", dead[:top])

    if shutil.which("npx"):
        pairs, found, formats = clones()
        new, _ = new_against(pairs, DUPLICATES_BASELINE)
        totals = ", ".join(f"{name} {v['percentage']} % ({int(v['clones'])} clones)" for name, v in formats.items())
        biggest = sorted(found, key=lambda c: -int(c["lines"]))[:top]  # type: ignore[call-overload]
        section(
            f"jscpd: {totals}; {len(new)} new against the baseline",
            [
                f"{c['lines']:>3} lines  {rel(c['firstFile']['name'])}:{c['firstFile']['start']}"  # type: ignore[index]
                f"  {rel(c['secondFile']['name'])}:{c['secondFile']['start']}"  # type: ignore[index]
                for c in biggest
            ],
        )
    else:
        section("jscpd: skipped, needs npx (Node.js)", [])

    binary = qmllint_binary()
    if binary:
        qml = qml_findings(binary)
        new, _ = new_against(qml, QML_BASELINE)
        kinds: collections.Counter[str] = collections.Counter()
        for key, count in qml.items():
            kinds[key.rsplit("[", 1)[1].rstrip("]")] += count
        section(
            f"qmllint: {sum(qml.values())} warnings ({len(new)} new against the baseline), without {sorted(QML_NOISE)}",
            [", ".join(f"{kind} {count}" for kind, count in kinds.most_common())],
        )
    else:
        section("qmllint: skipped, no qmllint of Qt 6", [])
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    report = commands.add_parser("report", help="all tools, a compact report")
    report.add_argument("--top", type=int, default=10, help="the worst findings to list per tool")
    report.set_defaults(func=cmd_report)
    commands.add_parser("check", help="vulture and jscpd against their baselines").set_defaults(func=cmd_check)
    commands.add_parser("vulture", help="dead code").set_defaults(func=cmd_vulture)
    for name, func in (("duplicates", cmd_duplicates), ("qml", cmd_qml)):
        command = commands.add_parser(name, help=f"{name} against the baseline")
        command.add_argument("--update", action="store_true", help="write the findings of now as the baseline")
        command.set_defaults(func=func)
    args = parser.parse_args()
    sys.exit(0 if args.func(args) else 1)


if __name__ == "__main__":
    main()
