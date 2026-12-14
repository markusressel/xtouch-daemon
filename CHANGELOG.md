# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.10.0] - 2026-12-14

### Added

- Sleep: the LCDs, LEDs, rings and meters of the control surface go off, the faders stay where they are (and follow
  the volumes), so nothing moves when it wakes. Turn it on and off with the switch `switch.<ns>_sleep` in Home
  Assistant, `xtouch-daemon sleep on|off|toggle`, or the button Sleep in the GUI. A touch lights up that strip for
  `sleep_peek` seconds (`[device] sleep_wake = "strip"`), or ends sleep (`"all"`); the press that wakes a strip does
  nothing else. The meters stop reading the audio meanwhile. `status` says when it sleeps.
- `xtouch-daemon agent-guide` prints a guide for a coding agent (Claude Code, Codex, ...) that edits the
  configuration for you: the words, the commands to run before and after an edit, what to ask you, and the common
  mistakes. The page [Coding agents](docs/guides/coding-agents.md) shows how to use it.
- `check-config --diff OLD` tells what an edit changes: the channels added, removed or changed, and each slot that
  shows something else, with the situations in which it does.
- `check-config --live` checks the file against this machine: outputs, inputs, cards and profiles that it names and
  that aren't there (with the name it likely means), and the outputs, inputs and applications that no channel takes.
- Buttons of an output or input with `choices`: `press = "choose:Phones,Speaker"` switches between those choices
  (one choice: to it), and `led = "choice:Speaker"` is lit while the strip shows it. Before, a button could only
  step through all choices, and only a program of your own could pick one.
- `xtouch-daemon presets [SEARCH]` lists the presets and the names each one stands for; `presets spotify` shows
  the presets that take Spotify.
- `xtouch-daemon reload` loads the file into the running daemon and says whether the daemon runs it, or prints its
  errors (exit code 1). `status` tells it too, in the new line `Configuration` (`config` with `--json`).
- The mixer: a click on the icon of an application plays or pauses its media player (MPRIS), also on a row that
  stays because its player is paused ("Paused · 4:12").
- `description` of a `custom` channel: the line under its name in the mixer (and its tooltip), e.g. "Brightness of
  the left screen", instead of "Custom · no sound".

### Changed

- The meters light up with what you hear: on Bluetooth headphones they wait as long as the sound takes to the ear
  (about 0.26 s with AAC), as a browser delays its video. The daemon reads the latency from PipeWire (`pw-dump`);
  wired outputs and inputs are as before. The meters show the level 40 times a second instead of 10, so they are
  never more than 25 ms off; the GUI still gets them 10 times a second. A dip by a single LED shows only when it lasts
  50 ms, so they don't flicker; `behavior.meter_smoothing` picks a slow fall (`"fall"`, by `meter_fall`) or no
  smoothing (`"off"`) instead.
- The mixer shows Even loudness for every `apps` channel; turning it on for one without `loudness` writes
  `loudness = "on"` into the file.
- `check-config --diff` names the options of a channel that changed, e.g. `channel out changed: solo.press,
  choices[Phones].max_volume`; `check-config` shows the range of a choice that has its own (`Phones (up to 200 %)`).
- `xtouch-daemon channel CHANNEL` says whether the channel is muted and names its output or input.
- `check-config --live` no longer lists the default output or input as one without a channel when a channel
  follows the default.
- The JSON Schema lists the actions of a button, for completion in editors.
- `status` and `simulate` explain the members of a pool that have no strip: `No strip for: mpv (pool apps: its
  slots show others, or no slot names it)`, instead of `Waiting for a slot of apps: app:mpv`.
- A `custom` channel with a fader and an encoder of its own shows the encoder's value on the second line of the LCD
  for a moment when you turn or push the encoder, e.g. the gamma of a screen next to its brightness, as the balance
  shows on audio channels. Before, only a channel with `lcd` did.
- The mixer: the badge of a row that stays a while ("Paused · 4:12") is a bar with rounded corners instead of a pill,
  and its fill drains with a straight edge that fits the bar.

### Fixed

- The meters of the mixer and the daemon (`pw-record`), the `pw-metadata` that follows the pins of the streams and
  the programs of `watch` end with them also when they are killed or the session ends: before, they ran on with
  nobody reading them.

[Unreleased]: https://github.com/markusressel/xtouch-daemon/compare/0.10.0...HEAD
[0.10.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.10.0
