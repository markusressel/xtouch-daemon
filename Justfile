default:
    @just --list

# install the project and the dev tools into .venv
sync:
    uv sync

# run the tests, in parallel (`-n0` runs them in this process, e.g. for a debugger)
test *ARGS:
    uv run pytest -n auto --dist worksteal {{ARGS}}

# run the tests in a random order (pytest-randomly, not a dependency: uv fetches it for the run), to find tests that
# depend on others; the header prints the seed: `just test-shuffled -n0 --randomly-seed=<seed>` runs that order in
# one process
test-shuffled *ARGS:
    uv run --with pytest-randomly pytest -n auto --dist load {{ARGS}}

# run the tests in parallel with coverage: fails below 92 %, or below 93 % without the GUI's Qt Quick part (gui/quick)
coverage:
    uv run pytest -n auto --dist worksteal --cov --cov-report=term-missing --cov-report=xml:.build/coverage/coverage.xml
    uv run coverage report --omit="*/gui/quick/*" --fail-under=93 --format=total

# how long the window takes to open each page and form the first time, and the longest it stands still meanwhile
# (run it twice: the first run fills Qt's cache of compiled QML)
probe:
    uv run pytest tests/gui/quick/probe_open.py -p no:xdist -q -s | grep -E "^OPEN"

# what the daemon costs: the start of its commands, what they import, and its work per event (meters, a state of
# the sound server, a mode, a reload), as a table; `--save` keeps the run as the baseline (.build/bench.json) the
# next runs compare with. Report only, never part of `check`: times vary with the machine
bench *ARGS:
    uv run python scripts/bench.py {{ARGS}}

# check style and formatting
lint:
    uv run ruff check
    uv run ruff format --check
    uvx codespell

# fix style issues and format the code
fmt:
    uv run ruff check --fix
    uv run ruff format

# check the types
typecheck:
    uv run pyright

# the measuring tools against their baselines (docs/development/quality.md): layers, dependencies, dead code, copied
# code, and the QML where Qt 6's qmllint is installed (CI has none); fails only on new findings
measure:
    uv run lint-imports
    uv run deptry src
    uv run python scripts/quality.py check
    uv run python scripts/quality.py qml

# a compact report of all measuring tools, with the worst findings of each (`--top 20` lists more)
quality *ARGS:
    uv run python scripts/quality.py report {{ARGS}}

# the coverage of the lines this branch changes against `base`, as CI checks a pull request (run `just coverage` first)
diff-cover base="origin/main":
    uv run diff-cover .build/coverage/coverage.xml --compare-branch={{base}} --fail-under=80

# everything CI checks
check: lint typecheck measure coverage

# build the documentation site into site/ (strict: broken links fail)
docs: docs-icon
    uv run --group docs zensical build --clean --strict

# a cold read of a documentation page: a reader who knows nothing of the project reports where it fails a newcomer
cold-read page report="":
    scripts/cold-read.sh {{page}} {{report}}

# copy the icon of the project (the one in the package, which the GUI uses) to where the site takes it from
docs-icon:
    cp src/xtouch_daemon/gui/quick/images/icon.svg docs/images/icon.svg

# write the JSON Schemas of the configuration and the voice chat bridge that the documentation publishes (a test
# checks that they are current)
schema:
    uv run xtouch-daemon schema > docs/config.schema.json
    uv run xtouch-daemon schema --bridge > docs/voice-chat-bridge.schema.json

# serve the documentation on http://localhost:<port>, rebuilt on changes (8000 is often taken)
docs-serve port="8001": docs-icon
    uv run --group docs zensical serve --dev-addr localhost:{{port}}

# serve the documentation of a commit, tag or branch on http://localhost:<port>, from a temporary worktree
docs-at ref port="8001":
    #!/usr/bin/env bash
    set -euo pipefail
    dir="$(mktemp -d)"
    git worktree add --detach "$dir" "{{ref}}"
    trap 'git worktree remove --force "$dir"' EXIT
    cd "$dir"
    # older refs have the copy committed
    for icon in src/xtouch_daemon/gui/quick/images/icon.svg src/xtouch_daemon/gui/qt/theme/images/icon.svg; do
        if [ -f "$icon" ]; then cp "$icon" docs/images/icon.svg; break; fi
    done
    # the Zensical of today: the ref may be older than the docs group
    uvx zensical serve --dev-addr localhost:{{port}}

# serve the published versions (the branch gh-pages, as fetched from origin) on http://localhost:<port>
docs-versions port="8001":
    git fetch origin gh-pages:gh-pages
    uv run --group docs mike serve --dev-addr localhost:{{port}}

# render the screenshots of the documentation into docs/images/ (offscreen, with a demo configuration): the GUI, the mixer
screenshot out="docs/images":
    uv run --extra gui python scripts/screenshot.py {{out}}
    uv run --extra gui python scripts/screenshot_mixer.py {{out}}

# run the daemon in the foreground
run *ARGS:
    uv run xtouch-daemon run {{ARGS}}

# build the release tarballs into dist/ (see RELEASING.md)
release-build out="dist":
    packaging/build-release.sh {{out}}

# release step 1: version, uv.lock and changelog of a release, committed and pushed to main once you confirm (RELEASING.md)
# without a version, releasekit proposes one from [Unreleased] of CHANGELOG.md
release-prepare version="":
    releasekit release prepare {{version}}

# release step 2: the GitHub release with its notes (and so the tag), the Release workflow, the AUR packages, the
# PKGBUILDs (RELEASING.md)
release-publish version:
    releasekit release publish {{version}}

# the release notes of a version from CHANGELOG.md, and replace the text of its GitHub release after you confirm;
# without a version, a preview of [Unreleased]
release-notes version="":
    releasekit release notes {{version}}

# pin haad-mqtt-autodiscovery to the commit checked out in ../haad-mqtt-autodiscovery (CI and releases build that one)
pin-haad-mqtt-autodiscovery:
    #!/usr/bin/env bash
    set -euo pipefail
    sibling=../haad-mqtt-autodiscovery
    if [ -n "$(git -C "$sibling" status --porcelain --untracked-files=no)" ]; then
        echo "warning: $sibling has uncommitted changes, which the pin does not include" >&2
    fi
    rev="$(git -C "$sibling" rev-parse HEAD)"
    if [ -z "$(git -C "$sibling" branch -r --contains "$rev")" ]; then
        echo "warning: $rev is not pushed yet, CI can't check it out" >&2
    fi
    echo "$rev" > packaging/haad-mqtt-autodiscovery.rev
    echo "packaging/haad-mqtt-autodiscovery.rev: $rev"
