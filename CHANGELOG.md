# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.14.1] - 2026-12-28

The mixer fits a computer without a control surface better, e.g. a laptop: no "Other" sections and no grey bars. The
lists of dropdowns stay inside the window.

### Changed

- **"Recording" instead of "Other recording".** The section of the mixer with the applications that record has the same
  name with and without channels, like "Playback". ([#195])
- **The mixer without a control surface.** While no control surface is connected, e.g. on a laptop, the sections are
  called "Outputs" and "Inputs" instead of "Other outputs" and "Other inputs", and all rows have the color of their
  section. A grey bar says that no strip shows the row, which means nothing without strips. ([#196])

### Fixed

- **Dropdown lists inside the window.** The list of a dropdown near the edge of the window, e.g. the profiles of a sound
  card in the mixer, no longer reaches out of it. ([#195])

## [0.14.0] - 2026-12-28

The mixer and the GUI stay complete when you change the zoom, and both use the zoom you set. One Mute can count for all
outputs of a channel, so your headphones stay muted when the speakers were.

### Added

- **One Mute for all outputs of a channel.** With `shared_mute = true`, a muted channel with `choices` stays muted when
  you switch to another output, e.g. from the speakers to your headphones, and an unmuted one stays unmuted. See
  [Choices](docs/configuration/channels/devices.md#choices). ([#193])

### Fixed

- **No sound from a muted output when its boost starts.** When you switched to a muted output with a
  [boost](docs/configuration/behavior.md#boost) for the first time, it could play for a moment. ([#193])
- **An empty window after zooming.** After you changed the zoom, the mixer could stay without its rows, and the GUI
  without its animations, until you opened it again. ([#194])
- **The zoom in a narrow mixer.** The toolbar of the mixer shows the zoom in percent at every width. Before, it
  disappeared in a narrow window, often because of the zoom itself. ([#194])
- **The zoom of a window opened from the other one.** The GUI opened from the mixer, or the mixer from the GUI, has the
  zoom you set. Before, the zoom applied twice: 125 % looked like 156 %. ([#194])

## [0.13.0] - 2026-12-24

One output can be two choices: Select switches a laptop between its speakers and its headphone jack. The mixer is
clearer without a configuration, and a mode can have its own color. The filters of even loudness hang less often, and
a game no longer starts at 0 %.

### Added

- **Switch between speakers and headphone jack.** A choice of an output or input can name a `port`, so the speakers and
  the headphone jack of a laptop are two choices of one output: Select, the mixer and `xtouch-daemon channel` switch
  between them, also while the headphones stay plugged in. `xtouch-daemon list-devices` lists the ports.
  See [Speakers and headphone jack](docs/configuration/channels/devices.md#speakers-and-headphone-jack). ([#192])
- **Meters without the delay of Bluetooth.** `behavior.meter_latency = false` makes the meters show the level as the
  application plays it, instead of waiting until you hear it on Bluetooth headphones. See
  [Meters](docs/configuration/channels/index.md#meters). ([#184])
- **The volume of new applications.** `behavior.new_app_volume` sets the volume of an application that plays for the
  first time, e.g. `50` for a game you start for the first time. Applications that played before keep their volume. See
  [The volume of new applications](docs/configuration/behavior.md#the-volume-of-new-applications). ([#185])
- **A color for each mode.** `color` of a mode (e.g. `color = "magenta"` in `[state.gaming]`) turns all LCDs that
  color while they show its label when the mode comes, so you recognize it at once. Before, the banner kept the colors
  of the strips, and on a dark strip it couldn't be read.
  See [States and modes](docs/configuration/slots.md#states-and-modes). ([#186])
- **A longer banner for a mode that comes by itself.** When a mode comes by itself, e.g. when a game starts, its label
  stays on the LCDs for 3 seconds (`switching.banner_auto`). A mode you pick keeps `switching.banner`. ([#187])

### Changed

- **Banners without split words.** The banner of a mode puts whole words on each LCD, left-aligned, so the gap
  between two LCDs never falls inside a word: "Gaming" and "reaper runs" instead of "Gam|ing" and "rea|per run|s". A
  word longer than an LCD goes on after a hyphen. The banner sits up to half an LCD left of the middle. ([#188])
- **A clearer mixer without a configuration.** A channel that controls a single output or input is one row in the mixer
  instead of two with the same volume. Applications that no channel controls stand under "Playback" instead of "Other
  playback", and keep their color while a strip shows them. The other "Other ..." sections show only
  while they have rows, and the strip numbers only while a control surface is connected.
  See [Channels from the daemon](docs/guides/mixer.md#channels-from-the-daemon). ([#190], [#191])
- **Names of the default channels.** Without a configuration file, the channels `out` and `mic` are called "Main output"
  and "Microphone" outside the LCDs, e.g. in the mixer. ([#190])
- **Names of ALSA programs in the mixer.** A program that plays through ALSA shows its own name, e.g. "mpv" instead of
  "PipeWire ALSA [mpv]". ([#190])

### Fixed

- **Silence from a hung filter.** The filter of [even loudness](docs/configuration/channels/applications.md#even-loudness)
  could hang when sound started again after a pause: the browser and even your headphones then stayed silent until the
  filter was killed. The filters, also those of `[boost]`, now keep their plugins loaded during a pause, which avoids
  most chances for the hang. The bug itself is in LSP Plugins. ([#189])
- **A game no longer starts at 0 %.** When a game started, its strip could take the 0 % of a stream that had just
  begun and set it on the game, and WirePlumber then saved that 0 for the game. If that happened to you, move the
  game's fader up once. ([#185], [#186])

## [0.12.0] - 2026-12-16

Your status bar can show a channel's LCD with `xtouch-daemon channel --watch`, and channels get long labels for places
with more room. The window "Device" warns about a stuck touch sensor, and the settings tell "not set" apart from a
chosen value.

### Added

- **The channel in your status bar.** `xtouch-daemon channel CHANNEL --watch` prints what the channel's LCD shows,
  e.g. `Phones 60%`, and again each time it changes: polybar, Waybar or i3blocks show it, and need no restart when
  the daemon restarts. `--format` picks the fields. See [Status bar](docs/guides/status-bar.md). ([#171])
- **Long labels.** `long_label` on a channel, a choice, a profile or a place in a slot gives the name for places with
  more room than the 7 characters of the LCD: the status bar, the mixer, the editor, and the entity names and slot
  sensors in Home Assistant, e.g. `Speakers`. The options of the selects stay the labels. See
  [Long labels](docs/configuration/channels/index.md#long-labels). ([#171])
- **A warning for a stuck touch sensor.** While a fader reports a touch without moving, the X-Touch Extender doesn't
  move its motor, and nothing the daemon sends changes that. The daemon now logs it, and the window "Device" says
  which fader it is until the sensor lets go; Hide hides the message until then. See
  [Faders without a touch sensor](docs/configuration/behavior.md#faders-without-a-touch-sensor). ([#172])
- **How long a dip waits.** `behavior.meter_dip_hold` sets how many milliseconds a dip by one LED has to last before
  the meter shows it, with `meter_smoothing = "dips"` (50 by default). See
  [Meter smoothing](docs/configuration/behavior.md#meter-smoothing). ([#173])
- **Boosts as rows in the settings.** The outputs and inputs of `[boost]` are a row each on the page Boost: the
  name, picked from your outputs or inputs or typed with wildcards, and its decibels. No more typing a table as text.
  ([#175])

### Changed

- **"available" instead of "always" in the info bar.** A channel that needs nothing to be there, such as an output
  without `devices`, no longer reads as if its slot always showed it: a candidate above it still wins while its condition
  holds. `xtouch-daemon why` says "always available". See [GUI](docs/guides/gui.md). ([#178])
- **"Not set" apart from a chosen value in the settings.** A choice has an entry such as `default: dips` first, which
  leaves the option out of the file; picking `dips` writes it. A switch says `default` beside it while it is not
  set. So choosing "fall" and back to the default leaves nothing to save. See [GUI](docs/guides/gui.md). ([#177])
- **The mixer's meters as on the control surface.** While the daemon runs, the meters of `xtouch-mixer` follow
  `meter_smoothing`, `meter_fall` and `meter_dip_hold`, and show a drop at once as the control surface does. The
  loudest LED still stays lit for a moment. ([#177])
- **Real audio on the meters of the preview.** A preview of your edits in the GUI (not Simulate) shows the meters
  of the audio that really plays, so `meter_smoothing` and `meter_dip_hold` look as on the control surface. Simulate
  still shows a made-up signal. ([#176])

### Fixed

- **All loudness profiles in the settings.** The page Loudness showed only Music and Movies: Speech and Night were
  missing. It shows all four now. ([#174])

## [0.11.0] - 2026-12-15

The daemon finds broken touch sensors by itself and stops trusting them, so a stuck sensor no longer holds a fader.
A restart no longer plays the sound louder for a moment.

### Added

- **Broken touch sensors found by themselves.** With `auto_touchless` (on by default), the daemon learns which touch
  sensors miss touches or stick on, treats those faders like `touchless_faders`, keeps watching them, and remembers
  it across restarts; the log says each decision and why. `touch_faders` lists faders whose sensor always counts.
  See [Faders without a touch sensor](docs/configuration/behavior.md#faders-without-a-touch-sensor). ([#167])

### Changed

- **Prettier release notes.** Each entry of the changelog starts with a bold lead-in, links its pull request and
  leaves the details to the docs; each version names its highlights. The GitHub release adds icons, links that work
  outside the repository, how to install, and the list of all pull requests (`scripts/release_notes.py`). ([#164])

### Fixed

- **No loud blip when the daemon restarts.** An application that moves into its loudness filter goes to 100 % only
  once it plays through the filter, and a boost starts and ends in an order that is never louder for a moment.
  Before, the sound played louder for a moment after a restart. ([#168], [#169])
- **A stuck touch sensor holds no fader.** On a fader in `touchless_faders`, the touch its sensor reports counts for
  nothing: only moves do. Before, a sensor that stuck on held the fader as touched, and its motor stopped following.
  See [Faders without a touch sensor](docs/configuration/behavior.md#faders-without-a-touch-sensor). ([#167])
- **The changelog is whole again.** A merge had removed the versions 0.1.0 to 0.9.0 and nine entries of 0.10.0 from
  `CHANGELOG.md`; they are back, and so are those nine in the notes of the 0.10.0 release. ([#164])

## [0.10.0] - 2026-12-14

The control surface can sleep: its lights go off, and a touch wakes it. A coding agent can now edit the configuration
for you, with `agent-guide` and the new checks `check-config --diff` and `--live`. The meters keep time with the sound
on Bluetooth headphones.

### Added

- **Sleep.** The LCDs, LEDs, rings and meters of the control surface go off, while the faders stay where they are.
  Turn sleep on and off with `switch.<ns>_sleep` in Home Assistant, `xtouch-daemon sleep on|off|toggle`, or the button
  Sleep in the GUI. A touch lights up one strip or ends sleep (`[device] sleep_wake`). See
  [Sleep](docs/configuration/behavior.md#sleep). ([#154])
- **Guide for coding agents.** `xtouch-daemon agent-guide` prints a guide for a coding agent (Claude Code, Codex, ...)
  that edits the configuration for you. The page [Coding agents](docs/guides/coding-agents.md) shows how to use it.
  ([#149])
- **What an edit changes.** `check-config --diff OLD` lists the channels added, removed or changed, and each slot that
  shows something else, with the situations in which it does. See
  [`check-config`](docs/reference/commands.md#check-config). ([#149])
- **Check against this machine.** `check-config --live` lists the outputs, inputs, cards and profiles that the file
  names and that aren't there, with the name it likely means. It also lists the outputs, inputs and applications that
  no channel takes. ([#149])
- **Buttons for some choices.** On an output or input with `choices`, `press = "choose:Phones,Speaker"` switches
  between the choices it names, and `led = "choice:Speaker"` is lit while the strip shows that choice. See
  [Choices](docs/configuration/channels/devices.md#choices). ([#153])
- **List of presets.** `xtouch-daemon presets [SEARCH]` lists the presets and the names each one stands for:
  `presets spotify` shows the presets that take Spotify. ([#151])
- **Reload command.** `xtouch-daemon reload` loads the file into the running daemon and says whether the daemon runs
  it, or prints its errors (exit code 1). `status` tells it too, in the new line `Configuration` (`config` with
  `--json`). ([#149])
- **Play and pause from the mixer.** A click on the icon of an application in the mixer plays or pauses its media
  player, also on a row that stays because its player is paused. See [Mixer](docs/guides/mixer.md). ([#145])
- **Description of a custom channel.** `description` sets the line under the name of a `custom` channel in the mixer,
  e.g. "Brightness of the left screen", instead of "Custom · no sound". ([#144])

### Changed

- **Meters in time with the sound.** On Bluetooth headphones the meters now wait as long as the sound takes to reach
  your ears, and they show the level 40 times a second instead of 10. `behavior.meter_smoothing` picks how they calm
  the flicker: hold a dip by one LED (the default), fall slowly (`"fall"`), or show every level (`"off"`). See
  [Meters](docs/configuration/channels/index.md#meters) and
  [Meter smoothing](docs/configuration/behavior.md#meter-smoothing). ([#163])
- **Even loudness for every application channel.** The mixer shows Even loudness for every `apps` channel. Turning it
  on for a channel without `loudness` writes `loudness = "on"` into the file. ([#154])
- **More detail in `check-config`.** `check-config --diff` names the options of a channel that changed, e.g.
  `channel out changed: solo.press, choices[Phones].max_volume`. `check-config` shows the range of a choice that has
  its own (`Phones (up to 200 %)`). ([#153])
- **Channel command.** `xtouch-daemon channel CHANNEL` says whether the channel is muted and names its output or
  input. ([#153])
- **Default sound device in `check-config --live`.** It no longer lists the default output or input as one without a
  channel when a channel follows the default. ([#153])
- **Button actions in the JSON Schema.** The schema lists the actions of a button, for completion in editors. ([#153])
- **Pool members without a strip.** `status` and `simulate` explain why a member of a pool has no strip, e.g.
  `No strip for: mpv (pool apps: its slots show others, or no slot names it)`. ([#151])
- **Encoder value of a custom channel.** A `custom` channel with a fader and an encoder of its own shows the encoder's
  value on the LCD for a moment when you turn or push the encoder. Before, only a channel with `lcd` did. ([#146])
- **Badge of a paused row.** In the mixer, the badge of a row that stays a while ("Paused · 4:12") is a bar with
  rounded corners instead of a pill. ([#145])

### Fixed

- **Meter processes after a crash.** The meters (`pw-record`), the `pw-metadata` that follows the pins of the streams
  and the programs of `watch` now end when the daemon or the mixer is killed or the session ends. Before, they ran on.
  ([#162])
- **Rows of paused players.** The mixer keeps the row of an application at least as long as the control surface keeps
  its strip. Before, the row of a paused player went after 5 minutes while its strip stayed. ([#157])
- **Details stay open.** In the mixer, pausing or playing an application no longer closes its open details. ([#155])
- **Boost of a choice.** In the mixer, Boost in the details of a choice (e.g. Speaker under `main_output`) changed
  nothing. It now goes into `[boost]` for the output of the choice. ([#154])
- **`simulate --playing` and pools of your own.** It filled only `auto` and `apps`: a pool of your own (e.g.
  `[pool.games]` with `@games`) stayed empty, as if no game played. ([#152])
- **Waiting for `devices`.** `status` no longer says that outputs and inputs without a channel wait for a slot of
  `devices` while no slot names `devices`. ([#152])
- **Even loudness after a restart.** An application of an `apps` channel with even loudness could stay out of its
  loudness filter after a restart of the daemon: louder than the fader said. Now the channel moves it back.
  See [Even loudness](docs/configuration/channels/applications.md#even-loudness). ([#147])
- **Shutdown sequence at logout.** At a shutdown or logout the control surface shows its shutdown sequence again.
  Before, the daemon ended with the X server (`XIO: fatal IO error`) before systemd stopped it. ([#143])
- **S/PDIF outputs and the meters.** A meter no longer sets the rate of an output it starts first. Before, an S/PDIF
  output could run at 16 kHz after Select, and its receiver played nothing while the meters showed sound. ([#142])
- **Media player paused at the end.** With `encoder = "media"`, a player paused at the end of its track (as Telegram
  does) no longer blinks its ring: the ring is dark as for a stopped player, and the strip stays. ([#156])

## [0.9.0] - 2026-12-13

0.9.0 adds the loudness profile `night` and boosts for quiet outputs and inputs. The daemon gets much sturdier: it
runs the last good configuration, starts failed parts again, has deadlines on other programs and a watchdog, and its
loudness filters outlive a crash.

### Added

- **Loudness profile `night`.** `loudness_profile = "night"` works as `movies` and also turns a short scream or bang
  down at once, as the night mode of a TV does. `compress_above` and `compress_ratio` in `[loudness.night]` tune it.
  See [Profiles](docs/configuration/channels/applications.md#profiles). ([#139])
- **Profiles that Rec switches through.** `loudness_profiles` of an `apps` channel lists the profiles that Rec and
  `xtouch-daemon channel CHANNEL loudness-profile --next` switch through, e.g. `["movies", "night"]` for day and night.
  By default all four. ([#139])
- **Loudness lab.** For development: `scripts/loudness_lab.py` plays an audio file through the real loudness filter
  in several variants and compares their levels. See [The loudness lab](docs/development/loudness-lab.md). ([#139])
- **Encoder ring at `push`.** The encoder of a `custom` channel with `push` lights the two LEDs at the ends of its ring
  while its value is at `push`, e.g. a gamma back at 1.0. The virtual device shows them too. See
  [A value](docs/configuration/channels/custom.md#a-value). ([#138])
- **Streams of filter chains.** The stream that plays the output of a PipeWire filter chain (e.g. an equalizer) is no
  application any more: no strip through `apps` or `auto`, no row in the mixer. `[behavior] hide_streams = "virtual"`
  also leaves out loopbacks and other virtual devices, `"none"` shows every stream as before. See
  [Streams that are not applications](docs/configuration/behavior.md#streams-that-are-not-applications). ([#127])
- **Boosts.** `[boost.outputs]` and `[boost.inputs]` make an output or input up to 20 dB louder, with a limiter, e.g.
  speakers that are much quieter than your headphones. The sound device keeps its name, strip and volume, and the
  mixer sets a boost in its details. It needs `lsp-plugins-lv2`. See [`[boost]`](docs/configuration/behavior.md#boost).
  ([#129])
- **Last good configuration.** A start with errors in the configuration file runs the last version of the file that
  loaded, instead of failing. The log, `systemctl --user status` and the GUI say so. See
  [A file with errors at the start](docs/configuration/index.md#a-file-with-errors-at-the-start). ([#128])
- **Watchdog.** The unit of `install-service` sets `WatchdogSec=30`, so systemd restarts a hung daemon, with the stacks
  of its threads in the log. A blocked event loop is logged and measured. Run `install-service` again to get it. See
  [`install-service`](docs/reference/commands.md#install-service). ([#128])
- **Parts that start again.** A part of the daemon that fails starts again by itself instead of ending the daemon or
  stopping silently (e.g. the slots, which froze the control surface). A bug in one strip leaves the others running,
  and a reload that fails keeps the configuration before. See [`run`](docs/reference/commands.md#run). ([#130])
- **Deadlines on other programs.** No other program can make the daemon hang: a sound server that doesn't answer is
  connected again, a media player that doesn't answer is skipped, and the stop takes at most 28 s, with the strips
  still going dark. See [`run`](docs/reference/commands.md#run). ([#131])

### Changed

- **Live view sends only what changed.** The GUI and the mixer get only what changed from the daemon instead of the
  whole state: while sound plays, about 250 bytes 10 times a second instead of 8 KB, at half the CPU time. A GUI or
  daemon from before keeps working. ([#141])
- **Faders that glide cost less.** A fader that glides no longer costs the live view a snapshot per tick of its motor.
  The fader in the GUI no longer runs ahead of the real one on a busy machine. ([#140])
- **Ring of a `balance` encoder.** The two LEDs at the ends of the ring light while the balance is exactly centered,
  instead of all the way to one side. They mean "at the default" now, as on a `custom` encoder at `push`. See
  [`balance`](docs/configuration/strip/encoders.md#balance). ([#138])
- **Filters outlive a crash.** The loudness filters and the boosts keep the sound playing while a crashed daemon starts
  again, and the next daemon adopts them. With systemd each runs in a scope unit, `xtouch-filter-...scope`. A normal
  stop still ends them. See
  [Filters outlive the daemon](docs/development/architecture/audio.md#filters-outlive-the-daemon). ([#137])
- **Filters and boosts start again.** A loudness filter or boost that ends, or can't start, starts again with growing
  waits up to 60 s, instead of every 2 s forever or never. The status line and the metrics show it. ([#132])
- **Repairs in the sound server.** The daemon repairs what a crash or another program left behind: a second filter of
  the same name, a hold sink of a profile switch, a boosted sound device that is no longer at 100 %. The filters of
  other programs stay. See
  [Filters and the reconciler](docs/development/architecture/audio.md#filters-and-the-reconciler). ([#132])
- **Restarts and stop of the service.** The unit of `install-service` waits longer, up to a minute, before it restarts
  a daemon that fails again and again, and gives its shutdown 30 s instead of 90 s. Run `install-service` again to get
  them. ([#128])
- **Less work per event.** With the GUI or the mixer connected, a tick of the meters costs the daemon about a third as
  much as before. `xtouch-daemon status`, `mode` and `ch` start about 0.1 s sooner. ([#136])
- **Desktop entry of the GUI.** It says "Hardware configuration" and leaves out the word mixer, so a search for
  "mixer" in an app launcher finds only the mixer. ([#126])
- **Sound cards in the mixer.** The mixer shows the sound cards and their profiles as its last section, Sound cards,
  instead of behind a button at the bottom. See [Sound cards](docs/guides/mixer.md#sound-cards). ([#135])

### Fixed

- **Value of a custom channel in the mixer.** The tooltip of its bar shows the value as its `format` writes it, e.g.
  `65%`, also while you drag, instead of a volume in dB. The value beside the bar follows a drag too. A daemon of an
  older version needs a restart for this. ([#135])

## [0.8.0] - 2026-12-12

0.8.0 brings the mixer, a window with a row per application, output and input, as in pavucontrol. The new command
`xtouch-daemon channel` lets other programs switch and change channels, and a choice with a wildcard now reaches every
output it matches.

### Added

- **Every output of a wildcard choice.** A choice with a wildcard in `device` and no `card` gives each output it
  matches a choice of its own, unless another choice names it: `bluez_output.*` reaches both of two pairs of Bluetooth
  headphones. Before, only the first match could be chosen. See
  [Several devices of one pattern](docs/configuration/channels/devices.md#several-devices-of-one-pattern). ([#118])
- **Channel command.** `xtouch-daemon channel` (short `ch`) switches the choice of a channel for other programs, e.g.
  a click in polybar: `channel main_output choose Speaker` works as Select does, also while the channel is on no strip.
  `--next`, `--previous`, `--toggle` and `--wait` refine it, and `channel` alone lists the channels, also as `--json`.
  See [`channel`](docs/reference/commands.md#channel). ([#117])
- **Volume, Mute and loudness from the command line.** `xtouch-daemon channel CHANNEL volume 40` (or `+5`, `-5`),
  `mute`, `loudness` and `loudness-profile` change a channel as its fader and buttons do, also while it is on no
  strip. The list of `channel` shows the volume, Mute and even loudness of each channel. ([#123])
- **Mixer.** `xtouch-mixer` (also `xtouch-daemon mixer`, "X-Touch Extender Mixer" in the menu of the desktop) shows a
  row per application, output and input, with its volume, meter, Mute, Default and output; drag a stream onto another
  output to move it. It replaces the page Mixer of the editor, and *View > Mixer* opens it. See
  [Mixer](docs/guides/mixer.md). ([#123])
- **Channels in the mixer.** While the daemon runs, the mixer puts the rows under the channel that controls them, with
  its choices and even loudness, and names the strip that shows a row. A custom channel gets its value, meter and
  buttons there. See [Channels from the daemon](docs/guides/mixer.md#channels-from-the-daemon). ([#123])
- **Pinned applications.** The dropdown of an application in the mixer starts with "Default · <the default output>",
  which follows the default output. Any other entry, or a drop onto an output, pins the application there; the same
  for a recording and the default input. "Default" needs `pw-metadata`. See [The rows](docs/guides/mixer.md#the-rows).
  ([#123])
- **Details and volume range in the mixer.** The details of a row show the format of the sound and, unlocked, a volume
  bar per channel. In Settings (F1), "Volume above 100 %" lets the bars end at 150 % or at 100 %; the bar of a channel
  ends at its `max_volume`. See [The view](docs/guides/mixer.md#the-view). ([#123])
- **Button labels.** A button takes a `label`, the name of what it does, e.g.
  `mute = { press = { run = "..." }, label = "Black" }`. The mixer shows it on the button of a custom channel, the
  tooltip on the virtual device starts with it, and the editor has a field for it. See
  [Buttons](docs/configuration/channels/custom.md#buttons). ([#123])
- **About dialog.** GUI: Help → About shows the version, the license, links to the project and to report an issue,
  and the versions of Python, Qt and PyQt the GUI runs on. ([#116])

### Fixed

- **Loudness filter after `speech`.** A loudness filter that switched from `speech` to another profile kept the
  measuring window of `speech` (30 ms instead of 20 ms) for a sudden loud part. ([#139])
- **Optional dependency of the AUR package.** `xtouch-daemon-bin` names `pipewire-audio` as an optional dependency:
  it has `pw-record`, which the LED meters and the meters of the mixer need. ([#125])
- **Rows that stayed faded out.** GUI: a row of a list that came back and moved at once (e.g. an output whose card
  switched profile) stayed an empty gap. A row that moves now always ends whole. ([#123])
- **Strip that jumped back after a switch.** A switch of a channel with choices (Select, `channel ... choose`, Home
  Assistant) keeps the new choice until the sound server reports its output as the default. Before, the strip went
  back to the old choice for a moment, and its fader jumped there and back. ([#122])
- **Mute of an `apps` strip with `loudness`.** Mute also shows when you mute all its applications elsewhere (e.g. in a
  mixer): the LED lights, and Mute on the control surface unmutes them again. Before, only a mute of the filter
  showed. ([#121])
- **Mute kept by the loudness filter.** An application you muted keeps its Mute when it moves into the loudness filter
  (a reconnect, switching `loudness` on, a restart of the daemon) and when the filter ends. Before, the move unmuted
  it. ([#121])
- **Browser beside its loudness filter.** After a restart of WirePlumber or PipeWire, a browser could play beside its
  loudness filter, about 20 dB louder, until it opened a new stream. The daemon now tries again to move the stream
  into the filter, and meanwhile it plays at the volume of the strip. ([#119])

## [0.7.0] - 2026-12-10

The daemon now tells what holds each slot and which timer runs, in `xtouch-daemon why`, the window Device and the page
Slots. New options of a channel (`present_after`, `keep_while_visible`, `needs_player`) keep short sounds off a slot and
keep an application on it while you can see it. The daemon can serve metrics for Prometheus, and the motor faders fight
the hand less.

### Added

- **Media player as a condition.** With `needs_player`, the sound of an `apps` channel counts only while the application
  also has a media player that plays or is paused. Telegram's voice messages and videos then get a slot, and its
  notifications don't. See [Options for slots](docs/configuration/channels/index.md#options-for-slots). ([#115])
- **Reasons and timers of a slot.** The live view tells what keeps each slot, channel and member of a pool in place, the
  timer that brings or drops it, and what the slot shows without it. `xtouch-daemon why` prints them, e.g.
  `chat stays: window Telegram; leaves in 12 s`. See [`why`](docs/reference/commands.md#why). ([#110])
- **Info bar in the window Device.** A bar under the strips says what holds each slot, shows its running timer with the
  seconds left, and tells what the slot shows after. See [The window Device](docs/guides/gui.md#the-window-device).
  ([#110])
- **Holds and timers on the page Slots.** Every line of the overview has a chip and a timer bar, a section "Coming up"
  lists all running timers, and the inspector has a block "Holds". See [The slots](docs/guides/gui.md#the-slots).
  ([#110])
- **Metrics for Prometheus.** `[metrics]` serves metrics at `/metrics` (off by default), e.g. for a dashboard in
  Grafana: connections, slots, states, the mode, button presses, programs, streams and the process. The GUI has them on
  the page Settings. See [Metrics](docs/reference/metrics.md). ([#100])
- **Visible windows keep a channel.** With `keep_while_visible`, a window of the application that you can see keeps its
  `apps` channel present after the sound stopped; `absent_after` counts from when the window is gone. On X11 only. See
  [Options for slots](docs/configuration/channels/index.md#options-for-slots). ([#105])
- **Delay before a channel is present.** `present_after` is the seconds a channel needs something to control before it
  counts as present, so a short sound such as a chat notification gets no slot. It is the twin of `absent_after`. See
  [Options for slots](docs/configuration/channels/index.md#options-for-slots). ([#102])

### Changed

- **New channel shows at once.** A slot that shows something else without a state as the reason (e.g. an application
  started) shows its strip at once, without the `[switching] banner`. ([#104])
- **One `apps` channel per application.** An application belongs to the first `apps` channel in the file whose `match`
  takes it. Before, every matching channel controlled it and was present, e.g. Telegram on its own channel also made
  `@voip` present. Where two `apps` channels match one application, the first one in the file wins. See
  [`apps` channels](docs/configuration/channels/applications.md#apps-channels). ([#103])
- **Shorter negated states on the LCD.** A negated state as the reason of a slot reads `!call` instead of `not call`, so
  more of the state's name fits. ([#99])
- **Drawing beside the options of a channel.** In the GUI, the drawing of the strip shows what the option you click into
  changes (e.g. the top of the fader for `max_volume`), and stays in view while you scroll. ([#98])
- **Square chips in list fields.** In the GUI, the chips of a list field have the corners of the field instead of round
  ends. ([#97])
- **One field for `watch` and `poll`.** In the GUI, the `watch` or `poll` of a binding is one field, "Program": the kind
  first, then the program. `every` shows only for a `poll`. ([#94])
- **Programs typed as in a shell.** In the GUI, a program and its arguments are one line
  (`notify-send 'Volume {value}'`) instead of a chip per argument, with placeholders in color, suggested after `{` and
  checked. A button's press, hold or
  LED that runs a program is one field, with its kind (`run`, `launch`, `watch`, `poll`) first. ([#91])
- **`custom` channels without `targets` in the GUI.** The form says what the bound parts control instead of showing an
  empty list. A text field too long for its value shows its start while you don't edit it. ([#90])
- **Documentation of `targets`.** The docs explain `targets` of a `custom` channel: one target names a screen once, as
  `{target}`, and with two or more, Select's `next` switches.
  See [Targets](docs/configuration/channels/custom.md#targets). ([#90])
- **LEDs follow a button at once.** A `custom` channel runs its `poll` programs as soon as a button's `run` ends, not
  after `every`. An LED with `poll` follows its button at once, e.g. whether the button blacked out a screen. ([#88])
- **Documentation of programs that need the screen.** Troubleshooting explains why a program such as `xrandr` fails when
  the service starts before the desktop, and how to start it with the graphical session. See
  [Troubleshooting](docs/guides/troubleshooting.md#no-display). ([#87])
- **Quick return of the control surface.** A control surface that comes back while the daemon runs (e.g. after its USB
  cable was pulled) shows everything again at once, without the startup sequence, and its faders get their values
  again. ([#96])

### Fixed

- **Flickering countdowns.** In the GUI, the countdowns of the page Slots change at once instead of fading every
  second. ([#114])
- **Fader above `top_clearance`.** A fader pushed above `top_clearance` by hand stays where you left it while its value
  is at the top, instead of moving back down. ([#113])
- **Faders dragged in Play.** In the GUI, a fader dragged in Play moves the fader of the control surface along at once,
  not only when you let go. ([#112])
- **`touchless_faders` did nothing.** The daemon now switches on at every connect that the X-Touch Extender reports
  faders that move without a touch. See
  [To the X-Touch Extender](docs/reference/hardware.md#to-the-device). ([#111])
- **Touchless faders fight the hand less.** A fader in `touchless_faders` that you let go near its value stays where you
  left it, and its target isn't sent again after a glide. See [Fader motion](docs/reference/hardware.md#fader-motion).
  ([#111])
- **Motors pushing at the top.** The top of a fader now sits `[faders] top_clearance` below its end stop (2 % by
  default), because the motor can't quite reach the end stop and kept pushing.
  See [`[faders]`](docs/configuration/behavior.md#faders). ([#111])
- **Faders that dipped after a `set`.** A fader of a `custom` channel or of a Home Assistant entity no longer follows
  the values on the way to the one it set, e.g. a screen brightness that fades or a light with a transition. ([#111])
- **Dark strip while a channel stays.** The strip of an `apps` channel stays lit with its volume while the channel is
  still present after its sound ended, instead of showing "idle". A media player that closes no longer drops the fader
  for a moment. ([#108])
- **Pooled `apps` channels left too early.** An `apps` channel that a pool hands out stays on its slot while it is
  present (`absent_after`, `keep_while_visible`), not only for the `hold` of the pool. ([#107])
- **Paused player made other channels present.** The paused media player of an application no longer makes later `apps`
  channels present, e.g. Telegram's player no longer made `voip` present. ([#107])
- **Paused video after a reload.** A paused video in a browser keeps its `apps` channel present and its strip active
  after a reload or a restart. The strips of `apps` channels keep their volume across a reload. ([#106])
- **Generic stream names.** An application whose stream has no name and no binary (e.g. Telegram's notifications) is
  named by its node (`Telegram`) instead of `Playback Stream`. ([#102])
- **Solo ran its `press` in the chord.** On the strips of the chord, Solo acts when you let go of it, and not at all
  when the chord took it. Elsewhere a button without a `hold` acts at once. See
  [Controls and the chord](docs/configuration/slots.md#controls-and-the-chord). ([#101])
- **Cut-off help in bindings.** In the GUI, the help of an option inside a binding is no longer cut off at the right
  edge. ([#98])
- **Backticks in the help of a binding.** In the GUI, the help of a binding shows its code as code. ([#94])
- **"Edit the channel" of a slot.** In the GUI, it opens that channel (or pool) on the page Channels, not only the
  page. ([#93])
- **Titles of `targets`.** In the GUI, an entry of `targets` shows its name as its title and its value below it,
  instead of "New". ([#91])
- **Command as one string.** In the GUI, a command written as one string shows a chip per argument, split as the daemon
  splits it, instead of a chip per character. An argument may come twice. ([#89])
- **Lost messages to the control surface.** The daemon paces what it sends, because the X-Touch Extender lost the end
  of a large burst, e.g. at the start of the test.
  See [To the X-Touch Extender](docs/reference/hardware.md#to-the-device). ([#85])
- **Missing names of options in lists.** In the GUI, the options inside an entry of a list and inside a binding show
  their names again. ([#83])

## [0.6.0] - 2026-12-08

The motor faders move more quietly, with new options in `[faders]`, and a strip with choices switches to your
headphones when they connect. Switching the profile of a sound card no longer pauses the media of browsers.

### Added

- **Switch on connect.** `switch_on_connect` on a choice makes the strip switch to its output when it connects
  (e.g. Bluetooth headphones), and back to the choice before when it disconnects.
  See [Choices](docs/configuration/channels/devices.md#choices). ([#82])
- **Fader speed.** `[faders] glide` and `slow_glide` set how fast the motor faders glide to a new volume and to the
  bottom, also on the GUI's page Extender. The virtual device glides with the same times.
  See [`[faders]`](docs/configuration/behavior.md#faders). ([#70])
- **Bottom clearance of the faders.** `[faders] bottom_clearance` lets a fader at volume 0 rest a little above its
  end stop, so its motor no longer knocks against it when it starts.
  See [`[faders]`](docs/configuration/behavior.md#faders). ([#75])
- **Soft start of the faders.** `[faders] ease_in` lets a fader come up to speed when it starts or turns around,
  instead of starting with an audible kick. See [`[faders]`](docs/configuration/behavior.md#faders). ([#73])
- **Position of the LCD text.** `[device] lcd_top` and `lcd_bottom` put the text of each line at the left edge or
  in the middle. The top line, with the label, is centered by default.
  See [`[device]`](docs/configuration/behavior.md#device). ([#78])

### Changed

- **Even loudness survives a restart.** What you switched with the buttons (on or off, and the profile) stays after a
  restart of the daemon, until `loudness` or `loudness_profile` of the channel changes in the configuration. ([#80])
- **Flash of a slot.** When a slot shows something else, its flash names the state only when one state decides it
  (`gaming`, `not call`). For `present` or a combined condition, the bottom line stays empty. ([#78])
- **Idle `apps` channels keep their fader.** With `lit_when_idle`, the fader stays at the volume while no application
  of the channel plays, and the fader and Mute set what its next stream plays at.
  See [`apps` channels](docs/configuration/channels/applications.md#apps-channels). ([#69])
- **Plugin versions on the page Voice chat.** GUI: the boxes of Mumble and TeamSpeak compare the plugin in the client
  with the one of this version, and the button says **Install**, **Update** or **Reinstall**. The result of an
  install shows in a banner, with what is left to do in the client. ([#67])

### Fixed

- **Loud moment when a stream enters a filter.** A stream that goes into a loudness filter no longer plays louder for
  a moment: it moves into the filter before it is raised to 100 %. ([#81])
- **`custom` channels with `watch` or `poll` at the start.** They no longer stop the daemon at its start ("no running
  event loop"). ([#79])
- **`lit_when_idle` with a loudness filter.** A channel with both (e.g. VoIP with `loudness = "on"`) keeps its fader
  too when its application quits, as long as a slot shows it. ([#76])
- **Fewer clicks when a fader stops.** A motor fader no longer clicks as often when it reaches its target. ([#73])
- **Profile switches paused browsers.** Switching the profile of a sound card (`choices`, `profiles`) no longer pauses
  the media of browsers, also behind a loudness filter.
  See [Choices](docs/configuration/channels/devices.md#choices). ([#71])
- **Quick presses of Select on choices.** The strip ends on the choice it shows last: a switch asked for again while
  the card still switches is no longer lost. ([#72])
- **Fader jump during a switch.** The fader of a strip with choices no longer jumps while the card switches to an
  output with another `max_volume`. ([#72])
- **Strip dark during a profile switch.** A choice in another profile no longer turns its strip dark for a moment:
  the strip keeps its backlight, fader and volume until the new output is there. ([#68])

## [0.5.0] - 2026-12-08

Applications of an `apps` channel can play at an even loudness, and the plugins of Mumble and TeamSpeak even out the
people in a call. A button can switch the effects and presets of EasyEffects.

### Added

- **Even loudness of a channel.** `loudness = "on"` on an `apps` channel runs the Autogain of LSP Plugins as a filter,
  so every application of the channel plays about as loud as the others; the fader still sets the volume.
  `loudness_profile` (`music`, `movies`, `speech`) picks how it evens out, the actions `loudness` and
  `loudness_profile` switch it on buttons.
  See [Even loudness](docs/configuration/channels/applications.md#even-loudness). ([#63])
- **Loudness filters need a package and a new unit.** The filters need `lsp-plugins-lv2`. Run
  `xtouch-daemon install-service` again: the service now has `KillMode=mixed`, so a stop ends the filters after the
  applications left them. ([#63])
- **Even volume of people.** The plugins of Mumble and TeamSpeak turn a quiet person up and a loud one down;
  `[voip] leveling = false` turns it off. It needs `lsp-plugins-lv2` and lilv, and the plugins of this version:
  install them again. See [Even volume of people](docs/configuration/channels/people.md#even-volume-of-people). ([#64])
- **EasyEffects on a button.** `press = { easyeffects = "effects" }` switches the effects of EasyEffects on and off,
  `{ easyeffects = "preset", preset = "night" }` loads a preset, and the LED shows what is on. With the Autogain,
  one button evens out all outputs. See [EasyEffects](docs/configuration/strip/leds.md#easyeffects) and
  [Loudness normalization](docs/guides/loudness.md). ([#62])
- **Slow steps on the splash screen.** GUI: a step of the start that takes longer than 1 s shows on the splash
  screen until it is done (e.g. "Reading the sound server"), and the log names it with its time. ([#52])

### Changed

- **Held applications keep their fader.** An application that an `apps` or `auto` slot holds after it stopped keeps
  its strip lit, and the fader and Mute set what its next sound plays at. You can turn down a notification sound that
  way. See [`apps` and `auto`](docs/configuration/channels/applications.md#apps-and-auto). ([#66])

### Fixed

- **Loudness filters after a PipeWire restart.** The filters start again at once when PipeWire restarts. Before, the
  channels played without them until the daemon restarted. ([#65])
- **Plugin install from a git clone.** `mumble-plugin --install` and `teamspeak-plugin --install` of a git clone
  install the plugin built from its sources, not that of an installed release, which may speak an older protocol.
  ([#64])
- **First GUI start after an upgrade.** It took 8 to 16 s on ZFS behind the splash screen. Qt now keeps the compiled
  QML in `$XDG_RUNTIME_DIR` instead of `~/.cache`: about 1 s, also the first time. ([#53])
- **Panels that jumped after a drag.** GUI: a panel (Device, Log) stays where you drop its handle, instead of jumping
  back and growing again. ([#60])
- **Meter of a muted strip.** A strip you mute shows its meter dark at once, instead of letting it fall for about
  2 s. ([#61])

## [0.4.0] - 2026-12-05

A pool of your own on one slot cycles through its applications, and the window you switch to brings its application
onto a strip. `xtouch-daemon status` shows what the running daemon shows on each strip, and most commands print JSON
with `--json`. The daemon finds a fader whose touch sensor seems broken, and the GUI shows a splash screen while it
starts.

### Added

- **Restart prompt after an upgrade.** When the GUI runs older code than is installed, a bar asks you to close it and
  open it again. It asks too when the daemon runs the file but the window finds problems in it. See
  [The service](docs/guides/gui.md#the-service). ([#51])
- **Mute LED for all strips.** `[behavior] mute_led` sets how the LED of Mute shows a muted strip on every strip,
  `"on"` or `"flash"`. A channel, a pool or a place can still have its own `mute_led`. See
  [Buttons and LEDs](docs/configuration/strip/leds.md). ([#49])
- **Focus follows the window.** With `[behavior] follow_focus` (on by default), the window you switch to brings its
  application onto a strip of its pool, if it plays but waits without one. It needs X11. See
  [The window in focus](docs/configuration/behavior.md#the-window-in-focus). ([#49])
- **Cycling a pool on one slot.** A pool of applications of your own on one slot shows its next application with
  `select = "next"` in `[controls]`, or with `encoder = "pick"`. Mute mutes all the applications of the pool that
  play. See
  [Pools of applications and of people](docs/configuration/slots.md#pools-of-applications-and-of-people). ([#49])
- **Command `status`.** `xtouch-daemon status` prints what the running daemon shows on each strip now and what each
  control does, its connections, the mode and the states that are on. See
  [`status`](docs/reference/commands.md#status). ([#45])
- **JSON output.** `--json` for `check-config`, `list-devices`, `list-apps`, `status`, `mode`, `why` and `simulate`
  prints one JSON object instead of the text, for scripts and coding agents. See
  [JSON output](docs/reference/commands.md#json-output). ([#45])
- **Splash screen of the GUI.** The name and the version show from the start until the window shows, while the strips
  play the startup sequence. The package `xtouch-daemon-gui-bin` now depends on `tk` for it. See
  [`gui`](docs/reference/commands.md#gui). ([#47])
- **Start times of the GUI.** The GUI logs how long each part of its start took, and its other messages from INFO on,
  to its standard error. ([#47])
- **Broken touch sensors.** When a hand moves a fader 3 times in a row without a touch, the daemon logs a warning. The
  GUI shows a banner with a button that adds the fader to `touchless_faders`. See
  [Faders without a touch sensor](docs/configuration/behavior.md#faders-without-a-touch-sensor). ([#50])

### Changed

- **Default sound devices in the popover Sound server.** The default output and the default input stand out in the
  accent color, with "default" behind their names. The inputs have their own red bar and count. ([#48])

### Fixed

- **Volume of new streams.** A strip of applications gives every new stream its volume. Before, a game whose streams
  started one after the other at 0 % got 0 % from its third stream on. ([#49])
- **Mute of new streams.** A muted strip of applications mutes a new stream too, so a muted game that starts again
  stays silent. ([#49])
- **Quick double presses.** Mute pressed twice quickly unmutes again, and Select as `default` pressed twice quickly
  goes on to the next sound device. ([#49])
- **Highlight under the mouse.** In the GUI, the highlight of buttons and rows fades in and stays, instead of flashing
  light gray and nearly going away. ([#48])
- **Message after a reload.** After the file changed on disk, the status line of the GUI says
  "Reloaded config.toml, which changed on disk." with the name of the file. ([#48])
- **Tooltips of the strips.** In the window Device, the tooltip of a strip shows again while the daemon runs. It shows
  under the mouse, and a tooltip keeps its line breaks. ([#46])
- **Tooltips of idle controls.** In the window Device, under Play, the tooltip of a control that does nothing at the
  moment says so, e.g. "Rec does nothing right now." ([#46])
- **Colors in tooltips.** Tooltips of the GUI color the words of the configuration and set the controls in bold, as
  the help of an option does. The tooltip of a strip colors the name of what it controls like a channel. ([#46])

## [0.3.0] - 2026-11-30

The GUI has a new window built in Qt Quick, and parts of a strip can be bound to entities of Home Assistant or to
programs of your own, up to custom channels. A TeamSpeak 3 plugin joins the one for Mumble, the daemon takes a changed
configuration file by itself, and it refuses to run as root or with a file that other users can change.

### Added

- **Previews of the sequences.** In the GUI, Settings → Extender shows a preview above the startup and the shutdown
  sequence: all 8 strips play the sequence picked, at its pace, over and over. A change to an option plays it from the
  start. ([#39])
- **Icons in Settings.** The navigation of Settings and the name of each option have an icon. ([#39])
- **Headers of the panels.** The windows Device and Log have a header again: drag it to a side of the window, or out
  of it to open the panel in a window of its own. Its buttons do the same without a drag, and hide the panel.
  See [The window Device](docs/guides/gui.md#the-window-device). ([#38])
- **Tooltips of what a control does.** In Play, the tooltip of a control says what it does on that strip right now,
  e.g. "Mutes Spotify; again unmutes it.", from the configuration and `[controls]` that run on the strip. A daemon of
  an older version tells none. ([#37])
- **Handle of the page Slots.** The handle between the cards and the inspector keeps its place for the next start, as
  on the pages Channels and States. ([#34])
- **History of a state.** On the page States, a bar for each quarter of an hour of the last day shows how long the
  state or mode was on and off; the mouse on a bar says it in minutes. See [GUI](docs/guides/gui.md#the-window). ([#34])
- **Pace of the sequences.** New options in `[device]` set the pace of `sweep`, `curtain` and `show`, separately for
  the startup and the shutdown, e.g. `startup_sweep_delay` or `shutdown_show_step`. The GUI shows only those of the
  chosen sequence. See [The pace of a sequence](docs/configuration/behavior.md#the-pace-of-a-sequence). ([#34])
- **Controls under the mouse in Play.** What the mouse can take glows under it (the knob, an LED of the ring, a
  button, the fader), with a tooltip of what a click, a drag and a hold do. A drag on the encoder shows its steps
  around the knob. ([#33])
- **Flashing Mute.** `mute_led = "flash"` makes the LED of Mute flash while the strip is muted, e.g. for your
  microphone. It works on a channel, a pool or the entry of one slot.
  See [Buttons and LEDs](docs/configuration/strip/leds.md). ([#33])
- **Channels with sound.** In the GUI, a channel with sound has a small animation after its name on the page
  Channels and after its chip on the slot cards, also when no slot shows it yet.
  See [GUI](docs/guides/gui.md#the-window). ([#33])
- **States from a program.** A state can follow a program of your own: `command = { watch = "..." }` or
  `{ poll = "...", every = 5 }` in `[state.<id>]`. The state is on while the program's newest line is `on`, `1`,
  `true` or `yes`. See [States and modes](docs/configuration/slots.md#states-and-modes). ([#32])
- **TeamSpeak 3 plugin.** The strips of people work with TeamSpeak 3.6 and later: who talks, the fader for each
  person's volume and Mute. `xtouch-daemon teamspeak-plugin --install` installs it into `~/.ts3client/plugins`;
  releases have it in `/usr/share/xtouch-daemon/`. See the [TeamSpeak guide](docs/guides/teamspeak.md). ([#23])
- **Page Voice chat.** The GUI has a box per voice chat client, Mumble and TeamSpeak, with whether its plugin is
  connected, the steps of its setup and a button that installs the plugin. ([#23])
- **JSON Schema of the configuration.** `xtouch-daemon schema` prints it, and the documentation publishes it. The
  example configuration points to it, so editors with a TOML language server (Taplo, Tombi) complete the options and
  mark mistakes. See [Editors and AI assistants](docs/configuration/index.md#editors-and-ai-assistants). ([#7])
- **JSON Schema of the voice chat bridge.** For plugins of other clients: `xtouch-daemon schema --bridge` prints it,
  and the documentation publishes it as `voice-chat-bridge.schema.json`.
  See [The voice chat bridge](docs/reference/voice-chat-bridge.md). ([#19])
- **Test of every control.** After its sweep, `xtouch-daemon test` lets each strip answer its own controls, so you can
  check every output of the control surface by hand. While the daemon runs, the command asks it to run the test.
  See [`test`](docs/reference/commands.md#test). ([#6])
- **Test the device in the GUI.** "Test the device" in the window Device runs the same test in the daemon, with a
  bar that says what each control does. The slots come back when the test ends.
  See [Test the device](docs/guides/gui.md#test-the-device). ([#6])
- **Log in the GUI.** View → Log (Ctrl+L) shows the log of the running daemon, colored by level, with a filter, a
  search and Follow. See [Log](docs/guides/gui.md#log). ([#9])
- **Reload on a change of the file.** The daemon takes a changed configuration file by itself, like a reload. A file
  with errors is logged and the current configuration stays.
  See [Applying changes](docs/configuration/index.md#applying-changes). ([#5])
- **Switch to the plugged-in control surface.** When the X-Touch Extender is plugged in while the daemon drives the
  virtual device, a bar in the GUI says so: "Switch to it" turns `[device] virtual` off and saves, "End the trial"
  ends "Try without a device". ([#13])
- **Bindings.** Every part of a strip (fader, encoder, the second line of the LCD, the color, the meter, each button)
  can be bound to Home Assistant or to programs of your own, e.g. a fader to the brightness of a screen. A channel
  without bindings works as before. The new option `lcd` is the second line of the LCD.
  See [Bindings](docs/configuration/strip/bindings.md). ([#15])
- **Watch or poll.** A binding takes `watch` (a program that prints lines) or `poll` (a program run every `every`
  seconds), e.g. `lcd = { poll = "date +%H:%M", every = 10 }`. It works for values, `lcd`, `color`, `meter`, LEDs,
  `present` and `[controls]`. See [Watch or poll](docs/configuration/strip/bindings.md#watch-or-poll). ([#15])
- **Custom channels.** `type = "custom"` is a strip with no defaults, every part it uses bound; `targets` switch what
  it controls. They replace the `command` channels of the development branch. `check-config` lists the programs per
  target. See [Custom channels](docs/configuration/channels/custom.md). ([#15])
- **Bindings in `[controls]`.** `[controls]` can give the fader, the encoder, a button, the meter, the color, the LCD
  or an LED of any slot to a custom channel, a program or Home Assistant, e.g.
  `8 = { meter = { watch = "cpu-load --watch" } }`. The GUI edits them as "Controls of slot 3" on the page Slots.
  See [Controls and the chord](docs/configuration/slots.md#controls-and-the-chord). ([#15])
- **Bindings belong to the channel.** Places and the built-in pools take only the look of a part; a binding belongs to
  the channel or to `[controls]`, and a pool of channels takes no options at a place. With `[mqtt]`, each part has an
  entity in Home Assistant. See [Places](docs/configuration/slots.md#places). ([#15])
- **Bindings in the GUI and Simulate.** A bind button next to a part binds it to Home Assistant or a program. Simulate
  runs the `watch` programs, never `set` or `run`.
  See [Simulate](docs/configuration/strip/bindings.md#simulate). ([#15])
- **Entities of Home Assistant.** With `[homeassistant]` (`url` and a long-lived token), parts show and set entities:
  `lcd = { entity = "sensor.cpu_temp" }`, a fader on `light.desk`, a press that calls `light.toggle`. They work on
  channels and in `[controls]`.
  See [An entity of Home Assistant](docs/configuration/strip/bindings.md#an-entity-of-home-assistant). ([#20])
- **Connection to Home Assistant.** The daemon connects only while the configuration uses entities, and tries again
  after a broken connection. A refused token is logged and not sent again until it changes.
  See [`[homeassistant]`](docs/guides/home-assistant.md#homeassistant). ([#20])
- **Entities in the GUI.** "An entity" in the bind button of a part suggests the entities of Home Assistant as you
  type. The page "Home Assistant API" tests the settings and shows the daemon's connection.
  See [Suggestions from Home Assistant](docs/guides/gui.md#suggestions-from-home-assistant). ([#20])

### Changed

- **Qt Quick window.** The GUI's window is new, built in Qt Quick, and every change animates. The AUR package
  `xtouch-daemon-gui-bin` needs `qt6-declarative`; the dependency on qt-themes is gone. Select and Play are one switch,
  and a second click on a pill closes its popover. See [GUI](docs/guides/gui.md). ([#34])
- **Faster pages and forms.** The window opens pages and forms faster and stays responsive meanwhile: they build over
  several frames, with a placeholder while that takes longer. The first open of the page Channels takes about a
  third of the time. ([#34])
- **Layout of the window.** Many smaller fixes of the new window: chips no longer reach past a narrow slot card,
  drop-down lists fit their entries, pages line up with the rail, and Qt's warnings go to the log of the GUI. ([#34])
- **Slot overview and candidates.** The overview of the slots says why a dark slot is dark, with every candidate it
  passed over. A slot card has only +; Remove sits in the inspector and removes only the candidate picked. ([#34])
- **List fields.** The chips of a list field sit in one box drawn like a text field, and Backspace in the empty field
  removes the last chip. ([#34])
- **Dark end of a slot card.** The rail of a slot card always ends in "nothing to show", the dark strip, so a card
  keeps its rows when its strip goes dark. ([#34])
- **Virtual device found faster.** The daemon looks for the virtual device every 0.1 seconds instead of every 2, so
  Play in the GUI starts right away. See [The virtual device](docs/guides/gui.md#the-virtual-device). ([#34])
- **Motion of changes.** Pills, buttons and rows fade to a new color, pages and panes fade into the next, and the
  what-ifs of Simulate grow and shrink. A what-if no longer blanks the cards for a moment. ([#34])
- **Pages closer to the rail.** The pages sit 12 pixels from the rail of the window Configuration instead of 24. ([#34])
- **Simulate starts from reality.** Simulate starts from what the daemon tells: the mode, the states, the absent
  channels and the pools. A what-if that differs from reality has a frame in the accent color.
  See [Simulate](docs/guides/gui.md#simulate). ([#34])
- **"Saved, running".** The pill next to Save and apply says "Saved, running" instead of "Saved, on the device". ([#34])
- **Live sound server.** The pill of the sound server and its popover follow the sound server at once. The button
  beside the pill is gone; the popover still has Read again. ([#34])
- **What-ifs of Simulate.** The what-ifs are a panel above the cards, grouped into mode, states, channels and pools,
  with a dot that says what each is now. `people`, `apps` and `devices` are their number of members only; the buttons
  "people fill" and "apps fill" are gone. ([#34])
- **Icons in the sound server pill.** The pill of the sound server shows icons with numbers for the outputs, the
  inputs and the applications instead of words. ([#34])
- **One page for Home Assistant.** The settings of `[mqtt]` and of `[homeassistant]` share the page "Home Assistant"
  in the GUI. ([#34])
- **Unbound LCD explained.** An unbound `lcd` says what the second line of the LCD shows for the type of its channel,
  e.g. "the volume, e.g. 46%, or muted", in the GUI and the configuration pages. ([#33])
- **Popover of the mode.** It explains modes at its top, and the states follow under a heading of their own. ([#33])
- **No header.** The header of the GUI is gone: the pill of the service is at the right end of the menu bar, and the
  pill of the mode sits over the middle of the drawing. ([#33])
- **Default and "Learn more".** The default of an option and its "Learn more" link are on a line of their own under
  its help. An unbound part says "not bound" and shows its default there. ([#33])
- **Pill "Virtual device".** The bar of the virtual device the window hosts is now the pill "Virtual device". Its
  popover plugs it in and out, switches it off, breaks the touch sensor of faders and restarts the daemon that drives
  it. See [The virtual device](docs/guides/gui.md#the-virtual-device). ([#33])
- **Picks on the page Slots.** A click picks a slot, a candidate or nothing, and the window opens with nothing picked:
  an overview of all slots takes the place of the inspector. "nothing to show" and `auto (no entry)` can be picked
  too and say why the strip is dark. See [The slots](docs/guides/gui.md#the-slots). ([#33])
- **Slot cards.** The backlight color is a small square inside the chip of a candidate, and picking a slot no longer
  scrolls the cards sideways. The path in the inspector ends in `● dark` while the strip is dark. ([#33])
- **Unset fields in gray.** A number field or drop-down list that shows its default shows it in gray. `absent_after`
  and `delay_off` show their default instead of "default: not set". ([#33])
- **Layout of the pages.** The pages reach the right edge of the window, the drawings of the parts on the page
  Channels are narrower with round corners, the pill of the sound server moved to the footer, and the row above the
  pages shows only on the page Slots. ([#33])
- **Words of the documentation.** The hardware is "the control surface", and a fact of the model names "the X-Touch
  Extender". Claims the code contradicts are fixed, e.g. only `run`, `check-config`, `list-apps`, `test` and `gui`
  take `-c`. ([#30])
- **Shorter documentation.** The documentation is a quarter shorter, with each topic on one page, checked by blind
  research with 28 user questions (`scripts/doc-research.py`). ([#29])
- **One word for one thing.** The documentation calls a sound device an output or an input, and gives each detail
  one home. ([#28])
- **Pages for first-time readers.** The user pages are rewritten in full sentences with examples, checked with
  `just cold-read docs/<page>.md`. ([#27])
- **Package `daemon`.** For developers: `xtouch_daemon.runtime` is now `xtouch_daemon.daemon`; no change in
  behaviour. ([#26])
- **Pictures of the controls.** The documentation shows a strip and its parts as the GUI draws them, rendered by
  `just screenshot`. The page GUI is split into shorter sections. ([#17])
- **Several voice chat clients.** Plugins of several voice chat clients can be connected at once, one per client, and
  the strips show the people of all of them. The state `voice_chat` is on while any of them is in a channel. The
  protocol stays version 1. See [The voice chat bridge](docs/reference/voice-chat-bridge.md). ([#19])
- **Menus Add.** The menus Add of the pages Channels and States, and Add source, say under each entry what it does,
  in groups. ([#16])
- **Sequence `show`.** `[device] startup = "show"` and `shutdown = "show"` run one wave of light and faders across
  the strips; the faders rise with the light instead of after it.
  See [Startup and shutdown sequences](docs/configuration/behavior.md#startup-and-shutdown-sequences). ([#8])
- **Dark drawing without the control surface.** While the daemon runs without the control surface, the strips of the
  drawing are dark. ([#8])
- **Pills by keyboard.** Tab reaches the pills that open details, Space or Enter opens the popover, and Esc closes it.
  See [Keyboard](docs/guides/gui.md#keyboard). ([#25])
- **Faster window.** The window opens about four times as fast, and a new theme takes about a sixth less time. ([#25])
- **Width of fields.** In a wide window a field beside its name is at most 640 px wide, with its reset button right
  after it. ([#15])

### Fixed

- **Sources of a state.** On the page States, the sources of a state and Add source are in a box of their own. ([#44])
- **Empty list fields.** An empty list field (e.g. `tags`) says "Type to add…" instead of "Add… ()". ([#43])
- **Previews of the parts.** The previews of the parts on the page Channels draw each step again after a channel of
  another type was open. ([#42])
- **Thumb of a switch.** The thumb of a row of buttons (Select and Play, Preview) fills its frame evenly. ([#40])
- **Balance in Play.** A drag on the encoder stops at the end of the balance and turns back at once, and the pointer
  on the knob lines up with the ring. ([#36])
- **Dots of the slot cards.** The cards of the page Slots no longer lose the dot of the candidate the control surface
  shows while the preview in the GUI starts. ([#34])
- **Page States without the daemon.** The page States had no connection to the daemon, so its dots, override buttons
  and history stayed empty. ([#34])
- **Glitches of Simulate.** A click on a what-if no longer scrolls the cards, and a card that grows no longer shows its
  old rows over the new ones. ([#34])
- **Paused media players.** A paused media player keeps its application on its slot again, until the player is
  stopped or closed. See [`apps` and `auto`](docs/configuration/channels/applications.md#apps-and-auto). ([#34])
- **End of the balance ring.** The ring of the balance showed its end LED from 90 % on; now the LEDs at the ends light
  only at 100 %. ([#33])
- **Ring in Play.** A click on an LED of the ring turns the encoder until the ring lights it, and a drag on the ring
  turns it like the knob. The LEDs at the ends mean "all the way". ([#33])
- **Low window Log.** The window Log can be made as low as its bar and one line. ([#33])
- **`apps` after `absent_after`.** `apps` and `auto` no longer keep an `apps` channel for the `hold` of the pool after
  it went absent, so a slot like `["browser if present", "apps"]` goes dark at once. ([#33])
- **Small GUI fixes.** The dot of a candidate in the path over the inspector sits on the middle of its text, and a
  popover no longer cuts the last line of a longer text. ([#33])
- **Facts of the documentation.** A changed `[device] name` or `virtual` takes a reload, not a restart, and only
  `fader = "homeassistant"` needs `[mqtt]`. ([#28])
- **More facts of the documentation.** The pages now match the program, e.g. the meters need PipeWire (`pw-record`),
  `xtouch-daemon test` runs through the running daemon, and `-c` belongs to each command. ([#27])
- **Help of `mumble-plugin --install`.** It said it opens Mumble's installer; it copies the plugin into Mumble's
  plugin folder. ([#27])
- **Crash on the menu bar.** The mouse on a title of the menu bar after a menu was closed no longer ends the
  GUI. ([#24])
- **Bridge with bad `capabilities`.** A line with `capabilities` that is not a list is ignored and logged; it ended the
  connection of the plugin. ([#19])
- **Page of the voice chat bridge.** It said that a new plugin replaces the connected one; the daemon refuses it. The
  page also explains `pre_fader_level`. ([#19])
- **Message of an ended preview.** When the daemon ends the preview on the control surface, the GUI says why for as
  long as the preview stays in the GUI. ([#25])
- **Crashes of the GUI.** An error in the window is logged instead of ending it with a core dump. Ctrl+C, SIGTERM, a
  new zoom while "Try without a device" runs, and a menu whose button goes away no longer crash it. ([#25])
- **Hangs of the GUI.** A form wider than its pane no longer makes a new theme take up to 15 s. A test of the broker
  always ends with a result, and a hanging `systemctl` is given up after 2 s. ([#25])
- **Memory and drawing of the GUI.** The window Log keeps the latest 5000 records, and menus and icons no longer stay
  in memory. After a new theme, hidden parts and the marks of "why" take its colors, and the dots of the states are
  sharp at every scale. ([#25])
- **Width of the window.** The bar over the drawing no longer makes the window wider than the screen gives it, and the
  entries of the list of channels no longer run into each other. ([#15])
- **Lists and menus inside the window.** The lists of drop-down fields, the menus and the suggestions open inside the
  window: they no longer grab the keyboard and the mouse, so screenshot tools and the keys of the window manager
  work. See [Menus](docs/guides/gui.md#menus). ([#15], [#16])
- **Simulate with `homeassistant` channels.** Simulate (the GUI and `xtouch-daemon simulate`) no longer fails on a
  channel of type `homeassistant`: it shows its label and `offline`. ([#15])
- **Hang at the end.** The daemon no longer hangs at its end while a client of the live view does not read; it drops
  such a client at once. ([#10])
- **Service buttons.** Start, Stop and Restart of the service no longer freeze the window until the daemon is
  done. ([#10])
- **Startup in the drawing.** A daemon that starts shows in the window at once, with its startup sequence. ([#12])
- **Shutdown in the drawing.** The drawing shows the shutdown sequence when the daemon stops. ([#8])
- **Changes of the file on disk.** A change of the configuration file on disk while the window is open is no longer
  overwritten by the next save: the window reads it again, or offers Reload or Keep mine.
  See [Changes of the file on disk](docs/guides/gui.md#changes-of-the-file-on-disk). ([#5])
- **AUR dependency.** `xtouch-daemon-gui-bin` 0.2.0-2 needs `xtouch-daemon-bin` of its version or a newer one, so an
  AUR helper can upgrade `xtouch-daemon-bin` first. An upgrade from 0.1.0 still needs one step by hand (see
  `RELEASING.md`).

### Security

- **No root.** The daemon refuses to run as root, because the commands of the configuration would run as root. As
  root, only `schema`, `simulate`, `--help` and `--version` work; no option allows it.
  See [Troubleshooting](docs/guides/troubleshooting.md#starting). ([#18])
- **Files other users can change.** The daemon refuses a configuration file that another user or the group can change,
  also through its directory or a link. The error names the fix (`chmod go-w ...`); on a reload, it keeps the running
  configuration. See [Configuration](docs/configuration/index.md). ([#18])
- **Readable secrets.** A `[mqtt] password_file` or `[homeassistant] token_file` that other users can read is a
  warning in the log. ([#18])

## [0.2.0] - 2026-11-19

This version adds pools of your own for applications and people, and buttons that each take a press, a hold and an
LED of their own. The GUI previews unsaved edits on a virtual twin of the control surface, has keyboard shortcuts,
and helps with a first configuration.

### Added

- **Keyboard shortcuts in the GUI.** The lists of Slots, Channels and States take Del, Ctrl+C, Ctrl+X, Ctrl+V (as
  TOML, so a text editor takes it), Ctrl+D to duplicate and F2 to rename; Ctrl+1 to Ctrl+4 show the pages. Help →
  Keyboard shortcuts lists them. See [Keyboard](docs/guides/gui.md#keyboard). ([#3])
- **Duplicate for states.** States in the GUI has a button Duplicate. ([#3])
- **Preview of unsaved edits.** The control "Preview" next to Save and apply picks where unsaved edits and Simulate
  show: "In the GUI" (on a virtual twin in the daemon that touches nothing real), "On the device" or "Off". Simulate
  and the preview in the GUI need a running daemon. It replaces "Try on the device". See
  [Preview](docs/guides/gui.md#preview). ([#3])
- **Pools of applications and of people.** `[pool.<id>]` with `kind = "apps"` or `kind = "people"` gives each member
  a strip while a slot names the pool, before `apps`, `people` and `auto`. The Add menu of Channels in the GUI has both.
  See [Pools of applications and of people](docs/configuration/slots.md#pools-of-applications-and-of-people). ([#3])
- **Pools of channels in the GUI.** The Add menu of Channels has "Pool of channels"; the pools of the file are listed
  under "Pools", with a form for their channels and side, and can be renamed and removed. ([#3])
- **Concepts page.** A new [Concepts](docs/concepts.md) page explains channels, slots, states, pools and the words
  that look alike; the start page and the README explain the model with an example. ([#3])
- **Links to the words of the project.** Pages link words such as slots, encoders and the GUI to where they are
  explained, at their first mention; a test checks it. ([#3])
- **Help for a first configuration.** The Add menu of Channels has "Output from the sound server" and "Input from the
  sound server", States has the starting points "In a call" and "Gaming", and empty lists and slots say what goes
  there. ([#3])
- **Channels to paste.** `list-devices --snippet` prints a channel for every output and input, ready to paste. See
  [`list-devices`](docs/reference/commands.md#list-devices). ([#3])
- **Self-test on the virtual device.** `test --virtual-device` (or `[device] virtual = true`) runs the self-test
  without the control surface. See [`test`](docs/reference/commands.md#test). ([#3])
- **Shorter tables of `check-config --all`.** A table of more than 12 rows shows only the situations that differ in
  one thing by default. See [`check-config`](docs/reference/commands.md#check-config). ([#3])
- **Setup tour.** The [Setup tour](docs/getting-started/tour.md) builds a whole configuration step by step, in the GUI
  and in the file. ([#3])
- **Better errors in the file.** An error names its line and says what is likely meant: the closest channel, option or
  state, or "two names in a row" for a condition like `in call`. ([#3])
- **Press, hold and LED of each button.** `select`, `rec` and `solo` of a channel each take what a press does, what a
  hold does and what the LED shows. `select = true`/`false` and `rec = "playing"` still work as short forms. The GUI
  has a row per button. See [Buttons](docs/configuration/strip/leds.md#buttons). ([#3])

### Changed

- **Duplicate on Channels.** Duplicate copies pools of your own too, and a copy of `mic_2` is `mic_3` (was
  `mic_2_2`). ([#3])
- **"Used by" as strips.** "Used by" of a channel or state shows the slots as a row of small strips, lit where a slot
  shows it; a click shows the slot. ([#3])
- **Forms of places.** A place in Slots groups its options like the cards of a channel, has the meter as one choice,
  and its buttons show only what their LED shows: what a button does belongs to the channel. ([#3])
- **Play looks like the control surface.** In Play, a click on the drawing selects no strip and the drawing shows no
  outlines; the selection comes back with Select. ([#3])
- **Aligned fields.** The text of number fields and the chips of list fields line up with the other fields. ([#3])
- **Lists with round corners.** The lists of Channels and States have round corners and a tinted selected line;
  scroll bars have round ends. ([#3])
- **Smooth drawing.** Meters and faders in the GUI move at the rate of the screen, and the daemon sends the live view
  only when something changed. Update the GUI and the daemon together: a GUI needs a daemon of this version. See
  [Live view](docs/guides/gui.md#live-view). ([#3])
- **Defaults in the help.** The help of an option ends with the value it takes when unset and Learn more ↗. ([#3])
- **Device and Choices in one list.** Device of an output or input channel writes `device` while its entries are
  sound devices alone, and `choices` once one has a label, a profile or a volume range. See
  [Choices](docs/configuration/channels/devices.md#choices). ([#3])
- **Form of a channel.** It starts with what its type controls, fits a narrow window, and shows `choices` and
  `profiles` as entries that open into their fields and drag into their order. The meter is one choice: before the
  fader, after it, or off. ([#3])
- **Fields for names.** Fields for sound devices, cards, profiles, applications and people open their list on a click
  and narrow it while typing; the ▾ menus are gone. See
  [Suggestions from the sound server](docs/guides/gui.md#suggestions-from-the-sound-server). ([#3])
- **Remembered outputs and inputs.** The daemon remembers the outputs and inputs it saw for 90 days, and the GUI
  suggests them while they are gone, e.g. Bluetooth headphones that are off. Del in the list forgets one. ([#3])
- **No daemon, no drawing.** Without a daemon the strips are dark and the pill says "No daemon", with how to start
  one. ([#3])
- **Encoder of a place.** The encoder shows its default (`default: pick`) instead of staying blank, and a pool of
  applications of your own offers no `pick`. ([#3])
- **Documentation layout.** The plugin internals and the haad controller sketch moved to Development; Troubleshooting
  has Voice chat and GUI; pages end with a "Next" pointer. ([#3])
- **Channels and pools apart.** The list of Channels and the box Shows of a candidate have two groups, "Channels" and
  "Pools". ([#3])
- **Empty new file.** A new file in the GUI starts empty instead of with the example's channels and slots. ([#3])
- **Renames follow.** Renaming a channel or state in the GUI renames it in the slots, conditions, pools and controls
  that name it. ([#3])
- **Tidy first save.** A file the GUI writes for the first time is written anew: sections in order, slots by number,
  no leftover comments of the example. ([#3])
- **Settings page Extender.** The page Device of Settings is now called Extender. ([#3])
- **New table rows.** A new row in `choices` or `profiles` is not part of the file until you type in it, so it shows
  no "required" error. ([#3])
- **Hint to start the service.** After "Save and apply" without a running daemon, the GUI points at the button that
  starts the service. ([#3])
- **Popover of the service.** A click on the pill of the service shows Restart, Stop, its unit and the connections of
  the daemon. The header keeps only what the service needs. See [The service](docs/guides/gui.md#the-service). ([#4])
- **Encoders by drag.** In Play, a drag on the knob of an encoder turns it, holding the knob presses it, and holding
  an LED of the ring turns the encoder to it. See [Select and Play](docs/guides/gui.md#select-and-play). ([#3])
- **Development docs by topic.** The architecture and the design of slots have a page per topic; replaced designs
  are under History. ([#3])

### Fixed

- **Mouse wheel on encoders.** With a touchpad or a smooth wheel, the wheel turned an encoder in Play only to the
  left; it now turns both ways. ([#3])
- **Scroll bar on slot cards.** A narrow slot card showed a scroll bar over its last candidate; the column of the
  cards scrolls instead. ([#3])
- **Options of built-in pools.** `[pool.apps]`, `[pool.auto]` and `[pool.devices]` refuse a `launch`, a `fader` and
  `encoder = "homeassistant"`, and `label` on them says why instead of "Extra inputs are not permitted" on every
  slot. The GUI no longer offers those. ([#3])
- **Node on the rail of a slot card.** The node sits in the middle of the first candidate's text now. ([#3])
- **Dot of a state.** The dot of a state sat below the middle of its text; it is drawn now. ([#3])
- **Solo buttons of the mode chord.** A mode picked by the chord now changes the strips of the Solo buttons at once,
  not only after the release. ([#3])

## [0.1.0] - 2026-11-18

The first release: the daemon drives a Behringer X-Touch Extender as a mixer for PipeWire, with channels, states and
slots that decide what each strip shows. A GUI edits the configuration and shows the control surface live, a virtual
control surface replaces the physical one, and Home Assistant and Mumble connect to the strips.

### Added

- **Virtual control surface.** `xtouch-daemon run --virtual-device` (or `[device] virtual = true`) runs the daemon
  without the physical control surface, and `xtouch-daemon virtual-device` runs the virtual one headless. The GUI
  opens it while the daemon waits for it: the mouse moves faders, presses buttons and turns encoders, and a bar
  unplugs it or breaks touch sensors. See [The virtual device](docs/reference/hardware.md#the-virtual-device).
- **Channels, states and slots.** `[channel.*]` say what a strip can control, `[state.*]` what goes on (a call, a
  game, a mode), and `[slots]` what each of the 8 strips shows, as candidates with conditions (`"voip if call"`).
  `[controls]` claim the controls of a slot, and the chord (Solo of strips 1 and 8) picks the next mode. See
  [Channels, states and slots](docs/configuration/slots.md).
- **Commands for slots.** `check-config` prints the table of the slots, `xtouch-daemon mode` lists and picks the modes,
  `xtouch-daemon why <slot or channel>` tells why a slot shows what it does, `xtouch-daemon simulate` shows what the
  slots show in given states, and `xtouch-daemon observe` records what plays for `simulate --replay`. See
  [Commands](docs/reference/commands.md).
- **Modes, states and slots in Home Assistant.** With `[mqtt]`, Home Assistant gets a select for the mode, a binary
  sensor and an override select per state, input switches for states, and a sensor per slot with what it shows. See
  [Home Assistant](docs/configuration/slots.md#home-assistant).
- **Slots in the GUI.** The GUI edits channels, states and slots on the pages Slots, Channels, States and Settings:
  a card per slot with its candidates, an inspector with why the slot shows what it does, and Simulate, which shows
  what the slots would show in another situation. See [The slots](docs/guides/gui.md#the-slots).
- **Presets.** Named groups of well-known applications, e.g. `match = ["@browsers"]` or
  `processes = ["@steam-games"]`, work in the lists that match applications by name. `check-config`, `list-apps` and
  the GUI show what each stands for. See [Presets](docs/configuration/presets.md).
- **Choices of sound devices.** `choices` on `output` and `input` strips puts several outputs or inputs, used one at a
  time, on one strip: Select switches to the next one, with the profile of its sound card if needed. The GUI picks
  them per line, and with `[mqtt]` a select chooses in Home Assistant.
  See [Choices](docs/configuration/channels/devices.md#choices).
- **Sound cards in `list-devices`.** `list-devices` shows the description of each sound card next to its name.
- **Launch an application.** `launch` on `apps` and `auto` channels: Select starts the command while the
  application doesn't run, e.g. Mumble with a `mumble://` URL. `launch_when_running` starts it always. See
  [Launching the application](docs/configuration/channels/applications.md#launching-the-application).
- **People of a voice chat.** The people of a voice chat get a strip each: their name on the LCD, lit while they
  talk, the fader for their volume and Mute to mute them. A `person` channel keeps one person on a strip. `[voip]`
  is optional and picks where people come from (`bridge` or `demo`).
  See [People](docs/configuration/channels/people.md).
- **Mumble plugin.** A plugin for Mumble 1.4 and later brings the people of your channel to the strips. Install it
  from the GUI's page "Voice chat" or with `xtouch-daemon mumble-plugin --install`; releases ship it in
  `/usr/share/xtouch-daemon/`. See [Mumble](docs/guides/mumble.md).
- **Participants in the live view.** The live view tells the names of the voice chat's participants and who is on
  which strip.
- **Screenshots.** `just screenshot` renders the screenshots of the README and the docs offscreen.
- **Live preview.** "Try on the device" in the GUI runs the unsaved configuration on the control surface and follows
  every change; turning it off or closing the window brings back the file. It needs a daemon of this version. See
  [Preview](docs/guides/gui.md#preview).
- **Lit when idle.** `lit_when_idle` on audio strips keeps the backlight of the LCD on while the strip has nothing to
  control.
- **Help in the GUI.** Every option has help in the GUI: a choice says what the chosen value does, a strip type what
  it controls, and "Learn more" opens the matching section of the docs.
- **100 % at the 0 dB mark.** `behavior.max_volume` is 130 by default: 100 % sits at the 0 dB mark of the faders
  (`behavior.unity_at`), and the travel above it amplifies. `max_volume = 100` puts 100 % at the top again. See
  [Volume range](docs/configuration/channels/index.md#volume-range).
- **AUR packages.** Arch Linux gets `xtouch-daemon-bin` (the daemon with the systemd user unit and the example
  configuration) and `xtouch-daemon-gui-bin` (the GUI on the system's PyQt6, with a menu entry). See
  [Arch Linux](docs/getting-started/install.md#arch-linux).
- **Packaged service unit.** `install-service` uses the unit of the package instead of writing one;
  `install-service --remove-override` removes a unit in `~/.config/systemd/user` that overrides it.
- **Service unit in the GUI.** The GUI shows which unit runs the service, removes one that overrides the package's
  ("Use the packaged unit"), and highlights Restart when the daemon runs another version than the one installed.
- **Version in the live view.** The live view tells the version of the daemon.
- **Window Device.** The GUI shows the control surface on every page: docked at any side or as a window of its own,
  kept for the next start. View → Device closes and opens it.
  See [The window Device](docs/guides/gui.md#the-window-device).
- **Resizable panes.** Handles between the two panes of the pages Slots, Channels and States set their widths, and
  each page keeps its share.
- **Previews of the controls.** The options of a channel are in cards by the part of the strip, each with a drawing
  that shows in a few steps what the options do on the control surface. See
  [Drawings of the parts](docs/guides/gui.md#drawings-of-the-parts).
- **Colors.** States (violet), channels (teal) and slots (orange) have their colors in the whole GUI, in both themes.
  See [Colors](docs/guides/gui.md#colors).
- **Shorter help.** The help of the options is written for someone at the control surface, with details behind
  "Learn more".
- **Condition field.** The condition of a candidate is a code field with colors, mistakes underlined in red and
  completion while typing (Ctrl+Space). See [Conditions](docs/configuration/slots.md#conditions).
- **Form of a state.** The form of a state asks in order: state or mode, then sources or a condition, never both.
  Delays and overrides are folded away until a state has one.
- **Cards of the slots.** The cards on the page Slots spell out what a condition means (`mum is in the voice chat`),
  join the candidates on a rail with the one shown marked, and say when a slot shows nothing. `xtouch-daemon why` and
  `simulate` say so too. See [Cards](docs/guides/gui.md#cards).
- **Pools.** Three built-in pools: `apps` (the applications that play and have no slot), `people` (the people of the
  voice chat) and `auto` (both). After an update from a development version, rename `[people]` to `[pool.people]`,
  move `hold` and `exclude` from `[pool.auto]` to `[pool.apps]`, and rename `in_auto` to `in_pool`; `check-config`
  names the old spellings. See [Pools](docs/configuration/slots.md#pools-of-applications-and-of-people).
- **Select and Play.** Above the drawing of the control surface in the GUI, Select moves slots by dragging, and Play
  makes the mouse a hand on the control surface, physical or virtual. "Try without a device" starts a daemon with the
  virtual device. See [Select and Play](docs/guides/gui.md#select-and-play).
- **Simulate on the control surface.** With "Try on the device" on, the GUI's Simulate runs on the control surface
  too; Home Assistant never sees it. See [Simulate](docs/guides/gui.md#simulate).
- **Window Configuration.** The GUI's pages are a window Configuration that docks at any side or floats. Its rail
  shows icons only, » shows their names.
- **Pills.** "Live" and the mode moved to the bar of the window Device. The pill of the service tells the worst
  problem of the daemon's connections, and a click lists them.
- **Title.** The GUI's title names the file, with • for unsaved changes.
- **Help without waiting.** The footer shows the first sentence of the tooltip under the mouse at once, and pills with
  ▾ open their details on a click. Popovers are drawn inside the window, so they don't grab the keyboard and mouse.
  See [Menu bar, footer and help](docs/guides/gui.md#menu-bar-footer-and-help).
- **Popover of a state.** The states above the cards of the slots open a popover: what turned the state on, its
  override, and "Simulate it off/on".
- **Sound server pill.** What the GUI read from the sound server is a pill: a click lists the outputs, inputs and
  applications, or why it couldn't, with "Read again".
- **Popover titles.** Popovers are titled with what they are about ("Connections", "Mode and states") and don't repeat
  their pill.
- **One row above the slots.** Simulate, the states and the sound server share one row above the slots. See
  [State bar](docs/guides/gui.md#state-bar).
- **Docs of the installed version.** "Learn more" opens the docs of the installed version, or of the latest version
  where that one has no page.
- **Plain inspector.** The inspector of a slot says plainly what a pool shows and what `[controls]` claims;
  `xtouch-daemon why` words pools the same way.
- **Path in the inspector.** The inspector of a slot starts with the path of its candidates (`Slot 3 › 1 games ›
  2 apps`), then why the slot shows what it shows. See [Inspector](docs/guides/gui.md#inspector).
- **Depth.** Lists that scroll cast a shadow where more is hidden, popovers a shadow on the window. The help colors
  people, applications and the controls of the control surface too.
- **Colored words in the docs.** The docs color states, channels, slots and the controls of the control surface as the
  GUI's help does.
- **Play on a waiting daemon.** Play with a daemon that waits for the virtual device opens the virtual device in the
  window and plays on it.
- **Reload switches the control surface.** A changed `[device] name` or `virtual` no longer needs a restart. While the
  daemon runs without a control surface, "Use the virtual device" in the GUI switches to the virtual one.
- **Plain question when a state switches.** Switching a state between sources and a condition lists what it removes,
  with "Remove and switch" and Cancel.
- **Picked candidate.** The picked candidate of a slot card is an even, rounded tint.
- **Docs sections.** The docs have sections: Getting started, Guides, Configuration, Reference and Development. Pages
  moved, so their addresses changed.
- **Icon.** An icon of four strips, in the README, the docs, the GUI and the desktop file of `xtouch-daemon-gui-bin`.
- **Versioned docs.** The docs have a version per release (and `dev` for main) with a version selector;
  `just docs-at <ref>` serves the docs of any commit locally.
- **Pool `devices`.** A built-in pool `devices` puts the outputs and inputs that no channel has on the slots that name
  it, e.g. a USB headset. `present(devices)` works in conditions. See
  [Devices without a channel](docs/configuration/channels/devices.md#devices-without-a-channel).
- **Menu bar.** The GUI has a menu bar: File, Edit, View and Help.
- **Stop.** "Stop" in the header of the GUI stops the service but leaves it enabled.
- **Strips as on the control surface.** The strips of the GUI look like the X-Touch Extender's: a ring of 13 LEDs,
  the negative LCD, a meter of 8 LEDs, the buttons and long faders with its dB scale.
- **Zoom.** The GUI zooms from 67 to 300 % with Ctrl++, Ctrl+-, Ctrl+0 and View → Zoom, kept for the next start. See
  [Zoom](docs/guides/gui.md#zoom).
- **Meter from Home Assistant.** `number.<ns>_<id>_meter` on `homeassistant` strips lets Home Assistant set the LED
  meter.
- **Home Assistant connection in the GUI.** The GUI shows the connection to Home Assistant and what is wrong with it,
  and "Test connection" tries the settings before they are saved.
- **Startup and shutdown sequences.** The strips light up after a connect and go dark at the end in a sequence:
  `[device] startup` and `shutdown` pick `instant`, `sweep` (the default), `curtain` or `show`. See
  [Startup and shutdown sequences](docs/configuration/behavior.md#startup-and-shutdown-sequences).
- **Exact values on the LCD.** The encoder shows the exact value of what it did on the LCD for 2 s, e.g. `L 15%` or
  `1:05`.
- **Faders without a touch sensor.** `[device] touchless_faders` makes faders whose touch sensor failed work without
  it. See [Faders without a touch sensor](docs/configuration/behavior.md#faders-without-a-touch-sensor).
- **Every move counts.** `[device] touch_required = false` makes every move of a fader count, e.g. a fingertip that
  pushes a fader from below.
  See [Faders without a touch sensor](docs/configuration/behavior.md#faders-without-a-touch-sensor).
- **Strip types.** `output` and `input` (a sound device, or the default one; Select makes it the default), `apps`
  (all streams of a group of applications), `auto` (the next application that plays) and `empty`.
- **Profiles.** `profiles` on `output` and `input` strips: Rec switches the sound card between profiles, e.g. analog
  and digital output. See [Profiles](docs/configuration/channels/devices.md#profiles).
- **Volume range.** `min_volume` and `max_volume` on strips and profiles set the range of the fader, up to 200 %. See
  [Volume range](docs/configuration/channels/index.md#volume-range).
- **Encoders.** `encoder` picks what the encoder does: `balance` (the default for sound devices), `volume`, `pick`
  (the default for `auto`), `media` (the default for `apps`, the media player over MPRIS) or `homeassistant`. See
  [Encoders](docs/configuration/strip/encoders.md).
- **Home Assistant on audio strips.** `encoder = "homeassistant"` or `fader = "homeassistant"` makes one control a
  number entity in Home Assistant, e.g. a light. See
  [Audio strips with Home Assistant controls](docs/guides/home-assistant.md#audio-strips-with-home-assistant-controls).
- **Motor faders.** The faders glide smoothly, follow changes made elsewhere and stay still while touched. Strips with
  nothing to control put their faders away slowly. See [Fader motion](docs/reference/hardware.md#fader-motion).
- **LCD, LEDs and encoder.** The LCD shows the label, volume and state on a backlight in the strip's color, Mute has
  its LED, and the encoder steps finely, a push resets.
- **Meters.** The LED meters show the level from `pw-record` captures.
  See [Meters](docs/configuration/channels/index.md#meters).
- **Strip type `homeassistant`.** The fader, encoder, LCD, LEDs and buttons of a strip become Home Assistant entities
  over MQTT discovery (`[mqtt]`). See [`homeassistant` channels](docs/guides/home-assistant.md#homeassistant-channels).
- **Rec and Solo indicators.** `rec` and `solo` pick what the LEDs show: recording, playing, default or muted. See
  [Indicators](docs/configuration/strip/leds.md#indicators).
- **Reconnects.** The daemon reconnects to the control surface and the sound server.
- **systemd user service.** `Type=notify`, reload on SIGHUP, journal log levels, and dark strips on shutdown.
- **Commands.** `run`, `check-config`, `init-config`, `list-devices`, `list-apps`, `test` and `install-service`. See
  [Commands](docs/reference/commands.md).
- **GUI.** `xtouch-daemon gui` (extra `gui`) edits the configuration with a preview of the strips, suggestions from
  the sound server and errors next to the options, keeps the comments of the file, reloads the daemon after saving
  and controls the service. See [GUI](docs/guides/gui.md).
- **One daemon at a time.** `xtouch-daemon run` notes its process and file in `$XDG_RUNTIME_DIR/xtouch-daemon.json`,
  and a second one doesn't start.
- **Live view.** The GUI shows the strips live from the running daemon and says whether the control surface runs the
  saved file. Strips move by dragging, and every edit can be undone (Ctrl+Z).
  See [Live view](docs/guides/gui.md#live-view).
- **Clip indicator.** When the audio of a strip peaks at full scale, its meter lights all 8 LEDs, the red one too.
- **Meter point.** `meter_point` picks whether the meters show the level before (`"pre_fader"`, the default) or after
  the volume and Mute of a strip (`"post_fader"`), in `[behavior]`, per channel and per place. See
  [Meters](docs/configuration/channels/index.md#meters).
- **Docs site.** A documentation site, published to GitHub Pages, from getting started to the architecture.

### Fixed

- **Pools used by `auto`.** The GUI said `apps` and `people` were unused while slots showed `auto`, and the help named
  `exclude` of `[pool.auto]` instead of `[pool.apps]`.
- **Window that jumped.** The GUI window no longer jumps when it opens, opens at a size the screen has room for, and
  fits smaller screens.
- **Window that grew.** The GUI window no longer grows wider while open: long texts end in … and the state bar
  scrolls sideways.
- **Short lists.** The list of a choice in the GUI opens under the field, with room for every value.
- **Save and apply.** "Save and apply" is on for a file changed outside the GUI while the daemon runs another version
  of it.
- **Mouse wheel.** The mouse wheel over a number, a choice or a slider scrolls the page instead of changing the value.
- **Options that jumped.** Selecting a strip no longer builds its page again, so the options stay in place.
- **Fader that jumped back.** A dragged fader no longer jumps back to its old value when let go.
- **Balance ring that flickered.** The ring of `encoder = "balance"` no longer flickers while the fader moves.
- **Late meters.** The meters no longer come up to 64 ms late: two meters of the same audio move together.
- **Faders after a power cycle.** After the control surface is switched off and on, the faders come up to their
  values again.
- **Meter that followed the default.** The meter of an output stays with it after Select makes another output the
  default.
- **Balance near the center.** A balance a hair off the center no longer lights only the center LED of the ring.
- **Volumes above 153 %.** Volumes up to `max_volume` 200 no longer end at 153 %.

[Unreleased]: https://github.com/markusressel/xtouch-daemon/compare/0.14.1...HEAD
[0.14.1]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.14.1
[0.14.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.14.0
[0.13.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.13.0
[0.12.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.12.0
[0.11.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.11.0
[0.10.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.10.0
[0.9.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.9.0
[0.8.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.8.0
[0.7.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.7.0
[0.6.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.6.0
[0.5.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.5.0
[0.4.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.4.0
[0.3.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.3.0
[0.2.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.2.0
[0.1.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.1.0
[#3]: https://github.com/markusressel/xtouch-daemon/pull/3
[#4]: https://github.com/markusressel/xtouch-daemon/pull/4
[#5]: https://github.com/markusressel/xtouch-daemon/pull/5
[#6]: https://github.com/markusressel/xtouch-daemon/pull/6
[#7]: https://github.com/markusressel/xtouch-daemon/pull/7
[#8]: https://github.com/markusressel/xtouch-daemon/pull/8
[#9]: https://github.com/markusressel/xtouch-daemon/pull/9
[#10]: https://github.com/markusressel/xtouch-daemon/pull/10
[#12]: https://github.com/markusressel/xtouch-daemon/pull/12
[#13]: https://github.com/markusressel/xtouch-daemon/pull/13
[#15]: https://github.com/markusressel/xtouch-daemon/pull/15
[#16]: https://github.com/markusressel/xtouch-daemon/pull/16
[#17]: https://github.com/markusressel/xtouch-daemon/pull/17
[#18]: https://github.com/markusressel/xtouch-daemon/pull/18
[#19]: https://github.com/markusressel/xtouch-daemon/pull/19
[#20]: https://github.com/markusressel/xtouch-daemon/pull/20
[#23]: https://github.com/markusressel/xtouch-daemon/pull/23
[#24]: https://github.com/markusressel/xtouch-daemon/pull/24
[#25]: https://github.com/markusressel/xtouch-daemon/pull/25
[#26]: https://github.com/markusressel/xtouch-daemon/pull/26
[#27]: https://github.com/markusressel/xtouch-daemon/pull/27
[#28]: https://github.com/markusressel/xtouch-daemon/pull/28
[#29]: https://github.com/markusressel/xtouch-daemon/pull/29
[#30]: https://github.com/markusressel/xtouch-daemon/pull/30
[#32]: https://github.com/markusressel/xtouch-daemon/pull/32
[#33]: https://github.com/markusressel/xtouch-daemon/pull/33
[#34]: https://github.com/markusressel/xtouch-daemon/pull/34
[#36]: https://github.com/markusressel/xtouch-daemon/pull/36
[#37]: https://github.com/markusressel/xtouch-daemon/pull/37
[#38]: https://github.com/markusressel/xtouch-daemon/pull/38
[#39]: https://github.com/markusressel/xtouch-daemon/pull/39
[#40]: https://github.com/markusressel/xtouch-daemon/pull/40
[#42]: https://github.com/markusressel/xtouch-daemon/pull/42
[#43]: https://github.com/markusressel/xtouch-daemon/pull/43
[#44]: https://github.com/markusressel/xtouch-daemon/pull/44
[#45]: https://github.com/markusressel/xtouch-daemon/pull/45
[#46]: https://github.com/markusressel/xtouch-daemon/pull/46
[#47]: https://github.com/markusressel/xtouch-daemon/pull/47
[#48]: https://github.com/markusressel/xtouch-daemon/pull/48
[#49]: https://github.com/markusressel/xtouch-daemon/pull/49
[#50]: https://github.com/markusressel/xtouch-daemon/pull/50
[#51]: https://github.com/markusressel/xtouch-daemon/pull/51
[#52]: https://github.com/markusressel/xtouch-daemon/pull/52
[#53]: https://github.com/markusressel/xtouch-daemon/pull/53
[#60]: https://github.com/markusressel/xtouch-daemon/pull/60
[#61]: https://github.com/markusressel/xtouch-daemon/pull/61
[#62]: https://github.com/markusressel/xtouch-daemon/pull/62
[#63]: https://github.com/markusressel/xtouch-daemon/pull/63
[#64]: https://github.com/markusressel/xtouch-daemon/pull/64
[#65]: https://github.com/markusressel/xtouch-daemon/pull/65
[#66]: https://github.com/markusressel/xtouch-daemon/pull/66
[#67]: https://github.com/markusressel/xtouch-daemon/pull/67
[#68]: https://github.com/markusressel/xtouch-daemon/pull/68
[#69]: https://github.com/markusressel/xtouch-daemon/pull/69
[#70]: https://github.com/markusressel/xtouch-daemon/pull/70
[#71]: https://github.com/markusressel/xtouch-daemon/pull/71
[#72]: https://github.com/markusressel/xtouch-daemon/pull/72
[#73]: https://github.com/markusressel/xtouch-daemon/pull/73
[#75]: https://github.com/markusressel/xtouch-daemon/pull/75
[#76]: https://github.com/markusressel/xtouch-daemon/pull/76
[#78]: https://github.com/markusressel/xtouch-daemon/pull/78
[#79]: https://github.com/markusressel/xtouch-daemon/pull/79
[#80]: https://github.com/markusressel/xtouch-daemon/pull/80
[#81]: https://github.com/markusressel/xtouch-daemon/pull/81
[#82]: https://github.com/markusressel/xtouch-daemon/pull/82
[#83]: https://github.com/markusressel/xtouch-daemon/pull/83
[#85]: https://github.com/markusressel/xtouch-daemon/pull/85
[#87]: https://github.com/markusressel/xtouch-daemon/pull/87
[#88]: https://github.com/markusressel/xtouch-daemon/pull/88
[#89]: https://github.com/markusressel/xtouch-daemon/pull/89
[#90]: https://github.com/markusressel/xtouch-daemon/pull/90
[#91]: https://github.com/markusressel/xtouch-daemon/pull/91
[#93]: https://github.com/markusressel/xtouch-daemon/pull/93
[#94]: https://github.com/markusressel/xtouch-daemon/pull/94
[#96]: https://github.com/markusressel/xtouch-daemon/pull/96
[#97]: https://github.com/markusressel/xtouch-daemon/pull/97
[#98]: https://github.com/markusressel/xtouch-daemon/pull/98
[#99]: https://github.com/markusressel/xtouch-daemon/pull/99
[#100]: https://github.com/markusressel/xtouch-daemon/pull/100
[#101]: https://github.com/markusressel/xtouch-daemon/pull/101
[#102]: https://github.com/markusressel/xtouch-daemon/pull/102
[#103]: https://github.com/markusressel/xtouch-daemon/pull/103
[#104]: https://github.com/markusressel/xtouch-daemon/pull/104
[#105]: https://github.com/markusressel/xtouch-daemon/pull/105
[#106]: https://github.com/markusressel/xtouch-daemon/pull/106
[#107]: https://github.com/markusressel/xtouch-daemon/pull/107
[#108]: https://github.com/markusressel/xtouch-daemon/pull/108
[#110]: https://github.com/markusressel/xtouch-daemon/pull/110
[#111]: https://github.com/markusressel/xtouch-daemon/pull/111
[#112]: https://github.com/markusressel/xtouch-daemon/pull/112
[#113]: https://github.com/markusressel/xtouch-daemon/pull/113
[#114]: https://github.com/markusressel/xtouch-daemon/pull/114
[#115]: https://github.com/markusressel/xtouch-daemon/pull/115
[#116]: https://github.com/markusressel/xtouch-daemon/pull/116
[#117]: https://github.com/markusressel/xtouch-daemon/pull/117
[#118]: https://github.com/markusressel/xtouch-daemon/pull/118
[#119]: https://github.com/markusressel/xtouch-daemon/pull/119
[#121]: https://github.com/markusressel/xtouch-daemon/pull/121
[#122]: https://github.com/markusressel/xtouch-daemon/pull/122
[#123]: https://github.com/markusressel/xtouch-daemon/pull/123
[#125]: https://github.com/markusressel/xtouch-daemon/pull/125
[#126]: https://github.com/markusressel/xtouch-daemon/pull/126
[#127]: https://github.com/markusressel/xtouch-daemon/pull/127
[#128]: https://github.com/markusressel/xtouch-daemon/pull/128
[#129]: https://github.com/markusressel/xtouch-daemon/pull/129
[#130]: https://github.com/markusressel/xtouch-daemon/pull/130
[#131]: https://github.com/markusressel/xtouch-daemon/pull/131
[#132]: https://github.com/markusressel/xtouch-daemon/pull/132
[#135]: https://github.com/markusressel/xtouch-daemon/pull/135
[#136]: https://github.com/markusressel/xtouch-daemon/pull/136
[#137]: https://github.com/markusressel/xtouch-daemon/pull/137
[#138]: https://github.com/markusressel/xtouch-daemon/pull/138
[#139]: https://github.com/markusressel/xtouch-daemon/pull/139
[#140]: https://github.com/markusressel/xtouch-daemon/pull/140
[#141]: https://github.com/markusressel/xtouch-daemon/pull/141
[#142]: https://github.com/markusressel/xtouch-daemon/pull/142
[#143]: https://github.com/markusressel/xtouch-daemon/pull/143
[#144]: https://github.com/markusressel/xtouch-daemon/pull/144
[#145]: https://github.com/markusressel/xtouch-daemon/pull/145
[#146]: https://github.com/markusressel/xtouch-daemon/pull/146
[#147]: https://github.com/markusressel/xtouch-daemon/pull/147
[#149]: https://github.com/markusressel/xtouch-daemon/pull/149
[#151]: https://github.com/markusressel/xtouch-daemon/pull/151
[#152]: https://github.com/markusressel/xtouch-daemon/pull/152
[#153]: https://github.com/markusressel/xtouch-daemon/pull/153
[#154]: https://github.com/markusressel/xtouch-daemon/pull/154
[#155]: https://github.com/markusressel/xtouch-daemon/pull/155
[#156]: https://github.com/markusressel/xtouch-daemon/pull/156
[#157]: https://github.com/markusressel/xtouch-daemon/pull/157
[#162]: https://github.com/markusressel/xtouch-daemon/pull/162
[#163]: https://github.com/markusressel/xtouch-daemon/pull/163
[#164]: https://github.com/markusressel/xtouch-daemon/pull/164
[#167]: https://github.com/markusressel/xtouch-daemon/pull/167
[#168]: https://github.com/markusressel/xtouch-daemon/pull/168
[#169]: https://github.com/markusressel/xtouch-daemon/pull/169
[#171]: https://github.com/markusressel/xtouch-daemon/pull/171
[#172]: https://github.com/markusressel/xtouch-daemon/pull/172
[#173]: https://github.com/markusressel/xtouch-daemon/pull/173
[#174]: https://github.com/markusressel/xtouch-daemon/pull/174
[#175]: https://github.com/markusressel/xtouch-daemon/pull/175
[#176]: https://github.com/markusressel/xtouch-daemon/pull/176
[#177]: https://github.com/markusressel/xtouch-daemon/pull/177
[#178]: https://github.com/markusressel/xtouch-daemon/pull/178
[#184]: https://github.com/markusressel/xtouch-daemon/pull/184
[#185]: https://github.com/markusressel/xtouch-daemon/pull/185
[#186]: https://github.com/markusressel/xtouch-daemon/pull/186
[#187]: https://github.com/markusressel/xtouch-daemon/pull/187
[#188]: https://github.com/markusressel/xtouch-daemon/pull/188
[#189]: https://github.com/markusressel/xtouch-daemon/pull/189
[#190]: https://github.com/markusressel/xtouch-daemon/pull/190
[#191]: https://github.com/markusressel/xtouch-daemon/pull/191
[#192]: https://github.com/markusressel/xtouch-daemon/pull/192
[#193]: https://github.com/markusressel/xtouch-daemon/pull/193
[#194]: https://github.com/markusressel/xtouch-daemon/pull/194
[#195]: https://github.com/markusressel/xtouch-daemon/pull/195
[#196]: https://github.com/markusressel/xtouch-daemon/pull/196
