# Code quality

Tools measure the code, so that nobody has to read all of it to find what to improve: functions that grew too
complex, imports that cross a layer, dependencies that are missing, dead code, copied code and mistakes in the QML.
`just quality` runs all of them and prints a short report with the worst findings of each:

```text
ruff, measuring rules (C90,PLR0913,PLR0915,BLE,PERF): 42 findings, also those a noqa or an ignore allows
  PLR0913 14, PERF401 8, C901 7, BLE001 7, PLR0915 6
  complexity  31  src/xtouch_daemon/slots/resolver.py:271 _contest
  ...
import-linter: 6 contracts kept, 0 broken
deptry: 0 dependency issues
vulture: 0 findings
jscpd: qml 0.71 % (10 clones), python 0.45 % (23 clones); 0 new against the baseline
   22 lines  src/xtouch_daemon/system/focus.py:74  src/xtouch_daemon/system/windows.py:86
  ...
qmllint: 125 warnings (0 new against the baseline), without ['missing-property', 'unqualified']
```

Start follow-up work from this report: the most complex functions, the biggest copies, the exceptions that a
`noqa` or an `ignore_imports` allows.

## The tools

| Job | Tool | Where it runs | Its configuration |
|---|---|---|---|
| Complexity, arguments, length of functions; `except Exception`; slow loops | ruff (`C90`, `PLR0913`, `PLR0915`, `BLE`, `PERF`) | `just lint`, CI | `[tool.ruff.lint]` in `pyproject.toml`: at most a complexity of 15, 8 arguments, 60 statements |
| The layers: what may import what | [import-linter](https://import-linter.readthedocs.io/) (`lint-imports`) | `just measure`, CI | `[tool.importlinter]` in `pyproject.toml` |
| Dependencies that are missing or unused | [deptry](https://deptry.com/) | `just measure`, CI | `[tool.deptry]` in `pyproject.toml` |
| Dead code | [vulture](https://github.com/jendrikseipp/vulture) (`scripts/quality.py vulture`) | `just measure`, CI | `[tool.vulture]` in `pyproject.toml`, `quality/vulture_whitelist.py` |
| Copied code, in Python and QML | [jscpd](https://github.com/kucherenko/jscpd) (`scripts/quality.py duplicates`, with `npx`) | `just measure`, CI | `quality/duplicates-baseline.json` |
| The QML | qmllint of Qt 6 (`scripts/quality.py qml`) | `just measure`, where it is installed | `quality/qmllint-baseline.json` |
| Tests for the lines a pull request changes | [diff-cover](https://github.com/Bachmann1234/diff_cover) | `just diff-cover`, CI on pull requests | at least 80 % of the changed lines |

The contracts of import-linter are the rules of [Architecture](architecture/index.md) and [GUI](architecture/gui.md),
written so that a tool can check them:

- Only the CLI imports `daemon` and `gui`, and the GUI never imports the CLI.
- `gui/domain` imports neither PyQt6 nor `gui/quick`: it stays free of the toolkit.
- `hardware/protocol` imports nothing of the project.
- `slots` imports nothing that talks to the device, the sound server, other processes or the network, also not
  through another module. The recorder (`slots/recording`) may read the media players.

Some tools were left out on purpose:

- radon and xenon measure the complexity as ruff's `C90` does already; their maintainability index points at no
  function to change.
- ruff's `PLR0911` and `PLR0912` (returns and branches) count what `C90` counts.
- ruff's `TRY` mostly wants exception classes for every message (`TRY003`), and `S` (bandit) flags every `assert`
  and every started process, which the daemon does on purpose.
- pylint finds copied code only in Python; jscpd finds it in the QML too.
- qmllint isn't in CI: the Qt of Ubuntu is older than the one of the PyQt6 wheels, and the wheels don't have
  qmllint. Its warnings `unqualified` and `missing-property` are left out: the QML uses objects from Python, which
  qmllint has no types for.

## The ratchet

The tools came when the code was already there, with findings in it. The findings that were left after the first
fixes are the baseline: CI fails only on a new finding, so the numbers can only go down. Each tool keeps its
baseline where it keeps its configuration:

- jscpd: `quality/duplicates-baseline.json`, the number of copies per pair of files.
- qmllint: `quality/qmllint-baseline.json`, the number of warnings per file and kind.
- ruff, import-linter and vulture have none left: their findings were fixed, or got an exception with the reason.
  Should one need a baseline again, it goes into `[tool.ruff.lint.per-file-ignores]`, the `ignore_imports` of a
  contract or `quality/vulture_whitelist.py`, under a comment `BASELINE`.

The baselines of jscpd and qmllint count per file, not per line, so that code that moves doesn't fail them.

Two rules keep the ratchet turning:

- New code adds no finding. A finding the code needs gets an exception at its place, with the reason: `# noqa: C901`
  and why the function is complex, a name in the upper part of `quality/vulture_whitelist.py`, an `ignore_imports`
  line with a comment.
- When you touch code that has a baseline entry, fix it and remove the entry. After fixing copies or QML warnings,
  `uv run python scripts/quality.py duplicates --update` (or `qml --update`) writes the smaller baseline; the check
  says when an entry is fixed.
