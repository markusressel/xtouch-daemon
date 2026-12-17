# xtouch-daemon: Guide for AI Agents

Drives a Behringer X-Touch Extender (Mackie Control over USB MIDI) as a hardware mixer for PipeWire. Python 3.14 (haad-mqtt-autodiscovery, a path dependency in `../haad-mqtt-autodiscovery`, requires it),
uv, src layout. Start with [docs/development/architecture/index.md](docs/development/architecture/index.md).

## Layout

| Path | Purpose |
|---|---|
| `src/xtouch_daemon/hardware/` | The device: Mackie Control codec (`protocol`, pure functions), raw MIDI device (`midi`, `/dev/snd/midiC*D0`), a strip with its motor glide (`strip`), the connection with reconnects and sequences (`surface`), sleep (`sleep`), the self-test. |
| `src/xtouch_daemon/audio/` | `AudioState` model, `AudioBackend` protocol, `PulseBackend`, `pw-record` meters, MPRIS media players; the loudness filters and boosts on the shared process manager `filters`, and `reconcile` (a pure `plan()` that repairs what is left behind or drifted in the sound server). |
| `src/xtouch_daemon/config/`, `config.example.toml` | pydantic configuration, split by topic (`files`, `model`, `sections`, `layout`, strip types, `inheritance`, `values`, `names`), and the example file. `config/presets.py` has the presets (`@browsers`, ...); `docs/configuration/presets.md` has their table, kept in line by a test. |
| `src/xtouch_daemon/strips/` | Strip controllers (`output`/`input`, `apps`, `auto`, `homeassistant`, `empty`, `voip`). |
| `src/xtouch_daemon/slots/` | Channels, pools, states, slots and their resolver (`docs/development/design/slots/index.md`), pure: `daemon/slots` runs it on the device, the GUI's Simulate and `xtouch-daemon simulate` and `observe` drive it too. |
| `src/xtouch_daemon/homeassistant/` | The API of Home Assistant (`[homeassistant]`): the WebSocket `client` (`HomeAssistant`, one connection, all entities, services; `fetch_entities()`), `states`, `parts` (what a part shows), `domains` (values and services by domain). `strips/entity.py` binds parts to entities. Tests use the in-memory Home Assistant in `tests/support/homeassistant.py`. |
| `src/xtouch_daemon/mqtt.py` | `MqttBridge`: the MQTT connection for Home Assistant (discovery, retained states, availability). |
| `src/xtouch_daemon/daemon/` | The running daemon (the GUI never imports it): `lifecycle` (signals, reload, shutdown, sd_notify), `rig` (a configuration on one surface), `desk` (the 8 strips and the hands on them), `slots` (channels, states and slots on the device), `binder` (what each slot shows), `controls`, `twin` (the virtual twin for previews), `homeassistant` (its entities), `slot_files` and `device_memory` (what it keeps across restarts). |
| `src/xtouch_daemon/system/` | The system around it: `tasks` (every task goes through `spawn()`/`Tasks`, long-lived parts through `Supervisor.supervise()`, consumers behind `guarded()`/`contained()`; never a bare `create_task()`), `instance` (runtime file), `systemd` (incl. controlling the user service), `processes` (`/proc`), `launch` (starting a strip's `launch` detached from the daemon; tests use `FakeLauncher`, `conftest.no_launches` makes a real start fail). |
| `src/xtouch_daemon/live/` | The live view of the device for the GUI over a Unix socket: `messages`, `codec`, `server`, `stream` (only what changed, for the GUI: `StreamSource`, `Follower`), `log` (the log of the daemon for the GUI). |
| `src/xtouch_daemon/cli/` | The CLI, one module per topic; `cli/__init__.py` puts the commands together. |
| `src/xtouch_daemon/voip/`, `integrations/mumble/`, `integrations/teamspeak/` | VoIP providers (`bridge` socket for plugins, `demo`), the messages of the bridge as pydantic models (`protocol`, the source of `docs/voice-chat-bridge.schema.json`); the Mumble plugin (C, CMake, vendored `MumblePlugin.h`) and finding, building and installing its bundle (`voip/mumble.py`). `test/fake_mumble.c` is the host `tests/voip/test_mumble_plugin.py` loads it into. The TeamSpeak 3 plugin (C, CMake; the build downloads TeamSpeak's SDK headers into the git-ignored `integrations/teamspeak/sdk/`, they can't be vendored) and installing it into `~/.ts3client/plugins` (`voip/teamspeak.py`); its host is `test/fake_teamspeak.c`. |
| `src/xtouch_daemon/gui/` | Optional `xtouch-daemon gui` (extra `gui`, PyQt6): `domain/` is toolkit-free and fully tested; `quick/` is the Qt Quick window: backends in Python (`window/`, `device/`, `forms/`, `pages/`) and the QML in `quick/qml/`. Forms come from the pydantic models, so new options need no GUI code. |
| `tests/` | Mirrors the source: `tests/<package>/test_<module>.py`; `tests/perf/bench_daemon.py` is the harness of `just bench` (not a test). Fixtures in the `conftest.py` files (the guards in `tests/conftest.py`), fakes and helpers that tests import in `tests/support/` (e.g. the in-memory MQTT broker in `tests/support/mqtt.py`). |
| `docs/`, `zensical.toml` | The documentation site (Zensical, published to GitHub Pages by `.github/workflows/docs.yml`): sections as folders, as in the navigation: `getting-started/` (install, first steps, without a device), `guides/` (GUI, Home Assistant, Mumble, troubleshooting), `configuration/` (an overview, `slots.md`, `channels/` with a page per type, `strip/` for encoders and LEDs, presets, behavior), `reference/` (commands, hardware and protocol, the voice chat bridge), `development/` (an index, `architecture/` with a page per topic, `design/` with `slots/`, `history/` for replaced designs). A new page goes into the section of its kind, and into `nav` of `zensical.toml`. Build it with `just docs`. |
| `quality/`, `scripts/quality.py` | The measuring tools (`just quality`, `just measure`): the baselines of jscpd and qmllint, vulture's whitelist. See [docs/development/quality.md](docs/development/quality.md). |
| `packaging/` | Release tarballs (`build-release.sh`), the pinned commit of haad-mqtt-autodiscovery, the GUI's `.desktop` file, the AUR packages (`aur/`, published with releasekit, see `releasekit.toml`). See [RELEASING.md](RELEASING.md). |

## Commands

```shell
uv sync
just test            # uv run pytest -n auto --dist worksteal (in parallel); one test: uv run pytest tests/<package>/test_x.py -k name
just test-shuffled   # the tests in a random order (pytest-randomly), to find a test that depends on another
just coverage        # in parallel too, fails below 92 %, or below 93 % without gui/quick (the QML window)
just lint            # ruff check (with complexity, arguments, length, blind except, slow loops) + ruff format --check + codespell
just typecheck       # pyright
just measure         # import-linter (layers), deptry, vulture (dead code), jscpd (copied code), qmllint where installed: new findings fail
just quality         # a compact report of all measuring tools with the worst findings: start improvements from it, don't guess
just diff-cover      # coverage of the lines this branch changes, ≥ 80 % (after `just coverage`; CI checks it on pull requests)
just check           # lint, typecheck, measure, coverage, like CI
just docs            # builds the documentation site (strict: broken links fail)
just screenshot      # renders docs/images/ (README and docs) offscreen from scripts/screenshot.py: after changes to the look of the GUI
just probe           # the time to open each page and form of the GUI the first time, and the longest stall meanwhile
just bench           # what the daemon costs: start of the commands, imports, work per event (meters, states, modes, reloads); `--save` keeps a baseline, later runs compare. Report only
```

## Rules

- Update the docs (README, `docs/`, `config.example.toml`, `CHANGELOG.md`) with every behaviour change. Verify every
  documented command and option against `cli/` and `config/`. Links between pages are relative (they work on
  GitHub and on the site); links to files outside `docs/` are absolute GitHub URLs. `just docs` must pass.
- Test what is likely to break: code that changes often, logic whose mistakes are silent or costly (the slot
  resolver, saving the file, volume math), and one happy path per feature. Don't add tests for code that rarely changes
  and is unlikely to break, for looks (colors, paddings, exact geometry) or for trivia (defaults, constants); a GUI test
  costs a window, and the GUI tests are most of the suite's time. Remove a test that fails now and then without a
  change (a flaky test) instead of retrying it. Coverage stays ≥ 92 % (lines and branches), ≥ 93 % without
  `gui/quick`.
- The C plugins are tested end to end (built with CMake, loaded into `fake_mumble` or `fake_teamspeak`, against
  `BridgeProvider`); those tests are skipped without cmake and a C compiler (the TeamSpeak ones also without its SDK).
  Never test against a real Mumble or TeamSpeak in the tests.
- No hardware and no PipeWire/PulseAudio in unit tests: use a fake `AudioBackend`, a fake pulsectl connection, a
  recording surface, a FIFO or pty for MIDI, a fake `pw-record` script.
- Tests run in parallel (pytest-xdist) and must not depend on each other or on the order they run in: a test that
  changes state of a module (a cache, `sys.modules`, a counter) puts it back. `just test-shuffled` finds those.
- Asyncio tests run in virtual time (looptime, `--looptime` in `addopts`): sleeps and timeouts take no real time, and
  `loop.time()` moves only with them. Measure time in async code with `loop.time()` or an injected clock, never with
  `time.monotonic()`, and assert durations exactly instead of polling. Tests with real processes, devices or buses
  (their answers come in real time) are marked `pytest.mark.looptime(False)`.
- A test leaves nothing behind: `conftest.no_leaks` fails it for a process it did not wait for (cancel and await the
  tasks that own processes, kill and wait for the processes). Tests see nothing of the machine they run on:
  `conftest.no_host` fails a test that touches the processes, sound devices, the user's files, the session bus or the
  runtime directory of the machine; a test that does so on purpose is marked `host`.
- Performance ([docs/development/performance.md](docs/development/performance.md)): measure with `just bench` before and
  after a change that touches a hot path (meters, the live view, the slot resolver, imports of the CLI). Tests guard
  counts (calls, messages, imports), never times.
- Type hints everywhere; `ruff` and `pyright` must pass.
- Code quality is measured ([docs/development/quality.md](docs/development/quality.md)): the existing findings are a
  baseline (`quality/*-baseline.json`; ruff, import-linter and vulture have none), CI fails on new ones. New code
  must not add violations; fix a baseline entry when you touch its code, and remove it. A finding the code needs
  gets an exception at its place with the reason (`# noqa: C901` and why). The layers are contracts of
  import-linter in `pyproject.toml`: a new rule of the architecture becomes a contract.
- GUI: never show a popup window (`Qt.WindowType.Popup`): it grabs the keyboard and the mouse, on X11 the whole
  display, so screenshot tools and the keys of the window manager stop working. Everything opens inside the window:
  `Popup`, `Menu`, `ComboBox` lists and `ToolTip` are items (`popupType: Popup.Item`, which our style in
  `qml/XTouchStyle` sets); details a click away are a `Popover` of `XTouch.Controls`; a panel moved out of the window
  is a `Window`, not a popup. `conftest.no_popups` fails a test in which a popup window shows.
- GUI QML: read [docs/development/qt-quick.md](docs/development/qt-quick.md) before writing QML: build only what
  shows, big things over several frames, names that hide others, the traps of layout, and how to measure (`just
  probe`).
- GUI logic: QML shows and moves, a backend in `gui/quick` decides (what a row shows, what a click changes). Colors,
  sizes and durations are `Theme.*`, never literals.
- GUI motion: a value that changes animates with a `Behavior` of `Theme.fade` or `Theme.resize`; a row that comes and
  goes is a `Reveal`; a text that changes is a `FadeText`; a list that changes row by row is a `KeyedListModel` with a
  stable key per row (`gui/quick/models.py`, `docs/development/design/motion.md`). Tests run without motion
  (`no_motion`, the durations are 0). GUI tests use `tests/support/quick.py` (`Ui`) and find items by `objectName`.
  A GUI test that only calls backends (forms, pages) and reads their state takes `app` (the `App` without a window,
  ~10 ms) instead of `ui` (a window, ~0.5 s).
- Git: on a branch, commit and push the finished, checked work; on `main` only when the user asks. Never force-push.

## Writing docs

The pages of `docs/` are for someone who meets the project for the first time. The terse style of the help texts
(below) is for one line under a field; it doesn't fit a page. On a page:

- Full sentences with their verbs. Never leave a verb out of a list ("`auto` and `apps` the applications that play"
  reads as a puzzle); a list of several things is a bulleted list.
- Explain a term with things the reader knows, the first time it appears, then an example. Never explain a term with
  two other new terms.
- Show before you tell: each concept gets a short example of the configuration, and the text says which parts of the
  example are which ("`buds` and `game` are channels, `auto` is a pool").
- A page answers the questions of its own task, at the level of its section (below). A link sends the reader on
  for details, not for what they need to finish the task here.
- Concrete beats general when it is as short: "your headphones", not "a device"; "while a game runs", not "in a
  situation".
- Examples and the text agree: a comment in an example says no less than the table it illustrates.
- One word for one thing, and never one word for two things:
    - The hardware is "the control surface": the daemon may drive other ones later. "The physical control surface"
      where the virtual one is the other choice. A fact of the model (8 strips, MC mode, its setup menu, the
      protocol) names it: "the X-Touch Extender". Never a bare "X-Touch" (that is the bigger desk, with 9 faders,
      which the Extender extends), "the device" or "the extender". A strip is one of its columns.
    - The GUI's names stay as the GUI shows them: the window "Device", the "virtual device" (the control surface
      drawn in the window), explained the first time on a page.
    - A sound device is "an output" (headphones, speakers) or "an input" (a microphone), or "a sound device" when
      it can be either. Never a bare "device" for it. Names in the configuration stay as they are: the types
      `output` and `input`, the pool `devices`, the option `device`.
    - "Application" for a program that plays sound, "stream" only where one application has several.
- Each detail has one home, by section, and the others link to it:
    - The front page, Concepts and Getting started: what it is, why, and one example. No defaults, timings or edge
      cases.
    - Configuration: every option, what it does, its default, an example.
    - Guides: one goal from start to end; options only as far as the goal needs them.
    - Reference: everything else: edge cases, timings, the protocol, every command and its output.
- Check a page with a cold read: `just cold-read docs/<page>.md` runs a reader that knows only the front page,
  Concepts and that page, and reports what it understood, what it had to guess, the sentences it stumbled over (with
  a severity) and contradictions. A page is done when the reader explains it back right and reports no severity 2 or 3.
  A cold reader can't see a vague word or a detail on the wrong level (a newcomer guesses and reads on): that takes
  a review by someone who knows the code.
- Check the docs as a whole with blind research: `scripts/doc-research.py scripts/doc-questions.json <out>/` gives
  each of the user questions in `scripts/doc-questions.json` (with their answers, checked in the code) to a reader
  that only has the user pages, their navigation and their links, as a user. Its report has the answer, the pages it
  read and their words, and what contradicts or repeats between pages. Grade the answers against the file (an agent
  that checks the code where they differ). Longer is not better: a change keeps every answer right and doesn't make
  a reader read more words for it. A new feature gets a question.

## Writing the changelog

`CHANGELOG.md` follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); its section of a version is the
text of the GitHub release (releasekit adds icons, links and the list of pull requests; `just release-notes` shows a
preview of `[Unreleased]`). Write it for someone who uses the project and decides whether to update:

- Each entry starts with a bold lead-in, a short noun phrase in sentence case with a period inside the bold, then one
  to three sentences: what changes for the user, with the option or command in backticks. At most about four lines
  of 120 characters.
- Details have their home in the docs: link the page (relative, `docs/configuration/behavior.md#meter-smoothing`)
  instead of repeating timings, edge cases or how it works. What someone must do after the update (a changed option,
  a step) stays complete in the entry.
- The pull request at the end, as a reference link: `([#163])`, several as `([#12], [#15])`; the definitions
  (`[#163]: https://github.com/markusressel/xtouch-daemon/pull/163`) sit with the links at the end of the file. The
  number exists only once the pull request does: add it in a commit right after `gh pr create`.
- Under the heading of a released version, before the first `###`, one to three sentences name its highlights.
- The headings stay the standard's, with `### Upgrade notes` first: `### Upgrade notes`, `### Added`, `### Changed`,
  `### Deprecated`, `### Removed`, `### Fixed`, `### Security`, in that order, each at most once per version
  (releasekit refuses others). `### Upgrade notes` is for what someone must do after updating (a breaking change); it
  makes the next version a major one, `### Added` a minor one.
- An image is optional: for a headline feature that users see, on its own line after the entry, indented like the
  entry: `  ![The mixer with long labels](docs/assets/releases/0.13.0-long-labels.webp)`. Keep it small (WebP or
  PNG, under about 300 KB, under `docs/assets/releases/`): it stays in the history. `scripts/screenshot.py` and
  `scripts/screenshot_mixer.py` make screenshots.
- The rules of "Writing docs" apply: full sentences, the same words ("the control surface", "an output").

Example:

```markdown
- **Meter smoothing.** `behavior.meter_smoothing` picks how the meters calm the flicker of music: hold a dip by one
  LED (the default), fall slowly, or show every level. See [Meter smoothing](docs/configuration/behavior.md#meter-smoothing). ([#163])
```

## Writing help

The help of an option is its attribute docstring (the GUI shows it under the field); what a value of a choice does is
in its `Meanings`. Write them for someone who looks at the device, after
the [Microsoft Writing Style Guide](https://learn.microsoft.com/en-us/style-guide/welcome/) (UI text), the
[Google developer documentation style guide](https://developers.google.com/style) and ASD-STE100 (Simplified
Technical English):

- Start with what changes on the device (or in the window), as the user sees it: "The backlight of the LCD.", not
  how the daemon does it. Then what the other values do, if that is not plain.
- Short sentences (at most 20 words), one idea each, active voice, present tense. Two or three sentences in all.
- A switch says what On does ("Select makes the device the default."); not "Whether ...". Off only if it is not
  the opposite.
- Numbers say their unit first: "Seconds ...", "The volume, in percent, ...".
- Not the default: the GUI adds "Default: ..." itself. Only a default that depends on something else ("by default
  `behavior.max_volume`").
- One example at most, at the end, with "e.g.".
- Edge cases, reasons and how it works go to the docs page the "Learn more" link opens.
- The same word for the same thing, the words of the GUI: state, mode, channel, pool, slot, strip, candidate.
  The GUI and the docs color them (and their sections in `code`, e.g. `[state.gaming]`, the pools `apps`, `people`,
  `devices`, and `present`; the docs by `docs/javascripts/entities.js`, with the words of `help_text`), so write
  them out; people and applications have the color of the channels. Write the controls of the device as they are
  printed (Select, Mute, Solo, Rec) or as words (fader, encoder, LCD): they stand out too.
- Options, values, commands and sections in backticks.
- Headings and titles (popovers, their rows, pages, docks) are short noun phrases in sentence case: "Connections",
  "Mode and states", "File"; no "The ...", no "What ...". A pill's popover doesn't repeat the pill: it explains it.
