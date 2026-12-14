# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

- The mixer: the details of a row start under its name (in a row under a channel too), with less room under them.
  A row no longer lights up under the mouse.
- Buttons without a fill of their own (Mute, the default, the details) turned darker under the mouse instead of
  lighter. The icon of a row lights up under the mouse only when a click on it does something.
- The mixer: pausing or playing an application closed its open details (its row changes as its stream ends and a
  new one starts); now they stay open.
- The mixer: Boost in the details of a choice (e.g. Speaker under `main_output`) changed nothing; it now goes into
  `[boost]` for the output of the choice. The lines of the details have room between them, so framed controls
  don't touch.
- `simulate --playing` filled `auto` and `apps` only: a pool of applications of your own (e.g. `[pool.games]` with
  `@games`) stayed empty, as if no game played.
- `status` said that outputs and inputs without a channel wait for a slot of `devices` while no slot names
  `devices`, so they never get one.
- An application of an `apps` channel with even loudness could stay out of its loudness filter after a restart of
  the daemon: louder than the fader said, and with the meter of its output. At the start, the repair of a boosted
  output moved it to the boost right after the channel had moved it into its filter, and the channel didn't try
  again. Now that repair leaves the streams alone that a channel moves into its loudness filter, and a channel moves
  a stream back whenever one it moved shows up elsewhere.
- At a shutdown or logout the control surface shows its shutdown sequence again. The X server ended before the
  daemon, and libX11 ended the daemon with it (`XIO: fatal IO error`), before systemd stopped it. The daemon now
  stops following the window in focus and the visible windows when the X server goes away, and runs on until it is
  stopped.
- The meters no longer set the rate of an output: a meter that was the first stream on an output that started (e.g.
  after Select of an S/PDIF output) made PipeWire run it at an allowed rate that is a multiple of the meter's 8 kHz,
  such as 16 kHz, so the S/PDIF receiver got 32 kHz and played nothing while the meters showed sound. The meters
  still record at 8 kHz but ask the graph for 48 kHz (`node.rate`), and PipeWire resamples for them.

## [0.9.0] - 2026-12-13

### Added

- The loudness profile `night` (`[loudness.night]`): as `movies`, with a compressor after the Autogain (the
  Compressor of `lsp-plugins-lv2`) that turns a short scream or bang down at once, as the night mode of a TV does.
  `compress_above` and `compress_ratio` tune it. In a film with screams 12 LU over the dialog, the loudest 3 % come
  out about 7 LU over the dialog instead of 10 with `movies`, with the dialog as loud. Every loudness filter has the
  compressor (a ratio of 1 in the other profiles, which passes the sound as it is), so a switch to and from `night`
  stays a change of controls, without a gap.
- `loudness_profiles` of an `apps` channel: the profiles Rec (`loudness_profile`) and `xtouch-daemon channel CHANNEL
  loudness-profile --next` switch through, e.g. `["movies", "night"]` for day and night. By default all four.
- `scripts/loudness_lab.py`, for development: plays an audio file through the real loudness filter in several
  variants at once, into temporary null sinks, and prints the dialog level, the loudest moments and the longest quiet
  stretch of each (docs/development/loudness-lab.md).
- The encoder of a `custom` channel with `push` lights the two LEDs at the ends of its ring while its value is at
  `push` (within half a `step`), e.g. a gamma back at 1.0. The virtual device shows them too.
- `[behavior] hide_streams`: the stream that plays the output of a PipeWire filter chain (e.g. an equalizer or a
  speaker boost) is no application any more: no strip through `apps` or `auto`, no row in the mixer, and its capture
  half doesn't count for `recording`. `"virtual"` also leaves out loopbacks, echo cancellation and other virtual
  devices, `"none"` shows every stream as before. The mixer follows the setting of the running daemon.
- `[boost.outputs]` and `[boost.inputs]`: an output or input gets louder by up to 20 dB, with a limiter (the
  Compressor of `lsp-plugins-lv2`) that keeps the peaks below full scale, e.g. speakers that are much quieter than
  your headphones. The sound device keeps its name, strip and volume; the daemon converts the volume when a boost
  starts or ends, and a new value applies without a gap. The details of an output or input in the mixer have a Boost
  box that saves into the file. `list-devices` and `channel` show the boost.

- A start with errors in the configuration file runs the last version of the file that loaded
  (`~/.local/state/xtouch-daemon/last-good.toml`) instead of failing, until the file loads again. The log, the status
  line of `systemctl --user status` and the GUI's pill ("Runs the last good version") say so, and the metric
  `xtouch_last_good_running`.
- systemd's watchdog: the daemon tells systemd every second that its event loop runs, and the unit of
  `install-service` sets `WatchdogSec=30`, so a hung daemon is restarted, with the stacks of its threads in the log.
  A blocked event loop (0.5 s or more) is logged, and its lag is in the metrics (`xtouch_event_loop_lag_seconds`,
  `xtouch_event_loop_lag_max_seconds`).
- A part of the daemon that fails starts again by itself, after 1 s, then up to 60 s between tries, instead of
  ending the daemon or stopping silently (e.g. the slots, which froze the control surface in its last layout). A
  bug in one strip is logged and the others go on. Only the connection to the control surface and the slots end the
  daemon, after 5 failures within a minute, so systemd starts it again. The status line and the metrics
  (`xtouch_component_restarts_total`, `xtouch_component_running`, `xtouch_task_failures_total`) show the parts that
  failed. A reload whose configuration fails to run keeps the one before, and the file watch goes on.
- Deadlines on the calls to other programs, so that none can make the daemon hang. A sound server that doesn't
  answer within 5 s (10 s for a profile switch) counts as lost: the daemon connects again, the faders work again, and
  a profile switch no longer blocks the next ones; a hold sink a switch left behind goes at the next connection. A
  media player that doesn't answer within 2 s is skipped. The stop takes at most 28 s: the loudness filters and the
  boosts end first, a step that hangs is logged by its name, and the strips still go dark. Timeouts are logged once
  per streak and counted in `xtouch_timeouts_total`.

### Changed

- The GUI and the mixer get only what changed from the daemon (the stream of the live view): a strip, the meters, or
  a part of its state, instead of the whole state at every change. While sound plays, that is about 250 bytes 10
  times a second instead of 8 KB, and half the CPU time of the live view. A GUI or daemon from before keeps working
  with whole states. A level of a meter builds only the strips anew, also for a GUI from before.
- A fader that glides costs the live view a snapshot when it starts, changes its course and arrives, no longer one
  per tick of its motor (100 a second): a volume change builds 3 snapshots instead of 52 and sends the GUI 2 lines
  instead of 7. A tick that comes late catches up, so the fader in the GUI no longer runs ahead of the real one on a
  busy machine.
- The two LEDs at the ends of the ring of a `balance` encoder light while the balance is exactly centered, its
  default, instead of all the way to one side (the outermost position still means all the way over). The two LEDs
  mean "at the default" now, as on a `custom` encoder at `push`.
- The loudness filters and the boosts outlive a crash of the daemon, so the sound plays on while it starts again, and
  the next daemon adopts them if their configuration is the same (an adopted boost keeps its volume). With a user
  manager of systemd each filter runs in a scope unit of its own, `xtouch-filter-<file>-<pid>-<n>.scope`, which stops
  with PipeWire; without one in a process of its own. A stop of the daemon, also `systemctl --user restart`, still
  ends them after their streams went back; a stop because the control surface or the slots failed too often leaves
  them running when systemd starts the daemon again. A filter whose program runs without its nodes starts again
  after 5 s (30 s for its first nodes).
- A loudness filter or a boost that ends, or whose program can't start, starts again after 2 s, then up to 60 s
  between tries, instead of every 2 s forever, or never after a failed start. Each is in the status line and the
  metrics like the other parts of the daemon.
- The daemon repairs what a crash or another program left in the sound server, at the start and after each change:
  the filter of a daemon that ended without its stop (outside systemd) or a second one of the same name ends, after
  its streams moved to the daemon's own filter; a hold sink of a profile switch whose process ended goes; and a
  boosted output or input itself goes back to 100 %, unmuted, not the default, without streams of its own. Something
  that keeps changing it is set back less and less often, with a warning in the log. The filters of another daemon
  or program are left alone. A filter switched off and on again quickly starts after its streams went back.
- The unit of `install-service` restarts a daemon that fails again and again after longer waits, up to a minute
  (`RestartSteps=5`, `RestartMaxDelaySec=60`), and gives its shutdown 30 s instead of 90 s (`TimeoutStopSec=30`). Run
  `install-service` again to get them.
- Less work per event: with the GUI or the mixer connected, a tick of the meters cost the daemon about a third as much
  as before (the live view no longer runs the slot resolver for each change it sends), a step of the slots about a
  third less, and the scan of the processes every 2 s about a quarter less. `xtouch-daemon status`, `mode` and `ch`
  start about 0.1 s sooner: a command imports only what it needs.
- The desktop entry of the GUI says "Hardware configuration" and leaves the word mixer out, in the settings of the
  menu: a search for "mixer" in an app launcher finds only the mixer.
- The mixer shows the sound cards and their profiles as its last section, Sound cards, a row per card with its
  profile in a dropdown, instead of behind a button in the bar at the bottom.

### Fixed

- The tooltip of the bar of a custom channel in the mixer says its value as its `format` writes it, from its `min` to
  its `max` (e.g. `65%` for a brightness from 0.3 to 1.0), also while you drag, instead of a volume with decibels
  (`0 % · −∞ dB` at the bottom). The value beside the bar follows a drag too. A daemon of an older version shows its
  current value; restart it for the rest.

## [0.8.0] - 2026-12-12

### Added

- A choice with a wildcard in `device` and no `card` stands for every output it matches that no other choice names:
  with two pairs of Bluetooth headphones, `bluez_output.*` gives each one a choice, `Buds` and `Buds 2` (or the start
  of its description without a `label`), and Select reaches both. Before, only the first match could be chosen. Name
  the pairs you own in choices before the pattern, and it catches the rest. In Home Assistant and `xtouch-daemon
  channel` the pattern's label stands for all of its outputs.
- `xtouch-daemon channel` (short `ch`): other programs tell the running daemon what to do with a channel, e.g. a click
  in polybar. `channel main_output choose Speaker` switches to a choice as Select does (the profile of the card first,
  without pausing the media of browsers), also while the channel is on no strip. `--next`, `--previous`, and
  `--toggle Phones,Buds` steps through some choices only; from another choice it goes back to the one of them chosen
  last. `--wait` returns once the switch is done, and the exit codes tell a refusal (1), none there (3), no daemon (4)
  and a daemon that is too old (5) apart. `channel` alone lists the channels and their choices, also as `--json`.
- `xtouch-daemon channel CHANNEL volume 40` (or `+5`, `-5`), `mute [on|off|toggle]`, `loudness [on|off|toggle]` and
  `loudness-profile NAME|--next` change a channel as its fader, Mute and buttons do, also while it is on no strip.
  `channel` shows the volume, Mute and even loudness of each channel, and its `--json` (and the live view) more about
  each one: its type, label, color, outputs or inputs, and playback streams.

- The mixer (`xtouch-mixer`, also `xtouch-daemon mixer`, "X-Touch Extender Mixer" in the menu of the desktop): a window
  with a row per application that plays or records, per output and per input, as in pavucontrol: a bar in the color of
  the channel that takes it, its name, a volume bar with ticks every 25 % (taller at 100 %), the volume in percent and dB, the device's 8-LED meter
  upright beside it, Mute, Default and the dropdown of the output it plays to. A drag moves the volume from where it
  started (a click alone changes nothing) and snaps to 100 %; the wheel over the bar steps 5 % (Shift: 1 %), and the
  keys work too. A click on a row opens its details: decibels, balance, port, card profile, even loudness. A stream
  moves to another output when you drag it there. A narrow window puts a row on two lines. While the daemon runs, it
  adds its channels with their choices and even loudness, which it switches through the daemon as the buttons of a strip
  do (of a daemon started before, only the choices), and the number of the strip of the control surface that shows a row. The zoom is the GUI's
  (Ctrl++, Ctrl+−). Compact rows and a window that stays on top suit a laptop. It replaces the page Mixer of the
  prototype: *View > Mixer* in the editor opens it.
  A click on the heading of a section folds it: the heading keeps its count and a line of what it holds. An
  application that stops keeps its row a while (5 minutes while its media player is paused, then 10 seconds), dim, with
  the time left and a shrinking bar; a volume or Mute set on it goes to its next stream. A volume that changes outside
  the mixer follows within 70 ms, and the fill of the volume bars is a softer shade of the row's color.
  While the daemon has channels, the rows each channel controls stand under it (a recording under the channel of its
  application's playback), with a chevron that folds them; the rest go into "Other playback", "Other recording",
  "Other outputs" and "Other inputs", with a grey bar. A row that changes its channel glides to its new place. The
  mouse resting on a row dims the rows not related to it.
  A channel with choices has a full row per choice under it: the active one, others with the live volume of their
  output, a volume set on one that isn't there goes to its output when it comes; its check switches to it. Rows in
  use, not in use and out of reach look apart. The rows related to one dim the others only while the mouse is on its
  color bar or strip tag. The channel shows its name with the choice under it. A held row says why and how long on a
  badge beside its name, also in compact rows. The live view tells each channel's `name`, the devices of its choices
  (`choice_devices`, `choice_patterns`), and the volume each remembered device had when it went.
  A channel looks in use while something plays or records through it, or while it is the default output; a
  microphone nothing records is not in use. A custom channel has its own volume bar for its value (written in its
  `format`), the level of its `meter`, and its buttons that have a `press`, all through the daemon: the live view
  tells their `value`, `level` and `buttons`, and `Act` takes `value` and `press` (feature `custom`).
  On the light theme, a color bar and a volume fill too pale for the window (a white or yellow channel) have a thin
  grey outline.
  The dropdown of an application starts with "Default · <the default output>": it follows the default output. Any
  other entry, and a drop onto an output, pins it there, also to the output that is the default now (before, that
  let it follow the default without a word); a pinned application shows a pin. The same for a recording and the
  default input. The pins are PipeWire's (`target.object` in its `default` metadata, through `pw-metadata`); without
  `pw-metadata` there is no "Default", as before. The details show the format of the sound ("Stereo · 48 kHz · 32-bit
  float") and the channels with a lock: unlocked, a volume bar per channel ("Front left", "Front right"); the mixer
  remembers the lock per application and device. Settings (F1, the button before the gear) has the switch "Volume
  above 100 %" (on: the bars end at 150 % as before; off: at 100 %) and the list of keys. The bar of a channel ends at
  its `max_volume`, which the live view tells (`ChannelView.max_volume`, and `min_volume` for its start). The bars of
  a group (a channel with its rows, or the rows of a section) share one scale, up to the furthest end in the group,
  so 100 % stands at the same place in each: a line across the track marks it, a bar takes only its own range (the
  track is thin beyond it), and the fill above 100 % is brighter.
- A button takes a `label`, the name of what it does, e.g. `mute = { press = { run = "..." }, label = "Black" }`.
  The mixer shows it on the button of a custom channel, the tooltip of the button on the virtual device starts with it,
  and the editor has a field for it. The live view tells it with each button of a custom channel.
- GUI: Help → About shows the version, the license, links to the project and to report an issue, and the versions of
  Python, Qt and PyQt the GUI runs on, in a dialog centered on the window.

### Fixed

- A loudness filter that switched from `speech` to another profile kept the measuring window of `speech` (30 ms
  instead of 20 ms) for a sudden loud part.
- The AUR package `xtouch-daemon-bin` names `pipewire-audio` as an optional dependency: it has `pw-record`, which the
  LED meters and the meters of the mixer need.
- GUI: a row of a list that came back and moved at once (e.g. an output whose card switched profile while its
  channel switched) stayed faded out, an empty gap: a row that moves now always ends whole.
- A switch of a channel with choices (Select, `channel ... choose`, Home Assistant) keeps the new choice until the
  sound server reports its output as the default, for at most 3 seconds. Before, the strip went back to the old
  choice for a moment, and its fader and volume jumped there and back.
- Loudness filter: Mute of an `apps` strip with `loudness` also shows when you mute all its applications elsewhere
  (e.g. in a mixer): the LED lights, and Mute on the control surface unmutes them again. Before, only a mute of the
  filter showed.
- Loudness filter: an application you muted keeps its Mute when it moves into the filter (a reconnect, switching
  `loudness` on, a restart of the daemon) and when the filter ends. Before, the move unmuted it.
- After a restart of WirePlumber or PipeWire, a browser could play beside its loudness filter, about 20 dB louder:
  the filter was not ready when the daemon moved the stream back into it, and the daemon didn't try again until the
  browser opened a new stream. It tries again every second now (up to 10 times), and meanwhile the stream plays at
  the volume of the strip.

## [0.7.0] - 2026-12-10

### Added

- `needs_player` of an `apps` channel: its sound counts only while the application also has a media player that
  plays or is paused. Telegram opens one for voice messages, videos and audio files, not for notifications, so
  those get no slot, without the wait of `present_after`.

- What holds a slot and which timer runs: the live view tells, per slot, channel and member of a pool (an
  application, person or sound device), what keeps it there (an application that plays, a window you can see, a
  state, ...) and the timer that brings or drops it (`present_after`, `absent_after`, the `hold` of a pool,
  `delay_on` and `delay_off` of states), and what the slot would show without it. `xtouch-daemon why` prints them,
  e.g. `chat stays: window Telegram; leaves in 12 s`.

- GUI: an info bar under the strips of the window Device says what holds each slot (paused, a window, a state,
  always), draws the timer that runs for it as a bar with the seconds left, and tells what the slot shows after.

- The page Slots shows what holds each slot and which timers run: a chip and a timer bar on every line of the overview,
  a section "Coming up" with all running timers, and a block "Holds" in the inspector with the reasons, the timer and
  what the slot shows next.

- `[metrics]`: the daemon serves metrics for Prometheus at `/metrics` (off by default), e.g. for a dashboard in
  Grafana: its connections, the channel of each slot, the states and the mode, the presses of the buttons, the programs
  it runs, the streams of the applications, and those of the process. The GUI has them on the page Settings, as
  "Metrics". See the reference page Metrics.

- `keep_while_visible` of an `apps` channel: a window of the application that you can see on a screen keeps the
  channel present after its sound stopped; `absent_after` counts from when the window is gone. On X11.

- `present_after` of a channel: seconds it needs something to control before it counts as present, so a short sound
  (the notifications of a chat application) gets no slot. The twin of `absent_after`.

### Changed

- A slot that shows something else without a state as the reason (e.g. an application started) shows its strip at
  once, instead of its label over an empty second line for `[switching] banner` seconds.

- An application belongs to the first `apps` channel in the file whose `match` takes it, also for the strip, for
  whether a channel is present and for the GUI. Before, every channel that matched it controlled it and was present
  while it played (e.g. Telegram on its own channel also made `@voip` present).

- The LCD shows a negated state as the reason of a slot with `!` (`!call`) instead of `not ` (`not call`), so more
  of the state's name fits.

- GUI: the drawing of a part of the strip beside the options of a channel shows the step about the option you click
  into (e.g. the top of the fader for `max_volume`), and stays in view while you scroll through its options. The
  drawing and its ‹ › stand in the middle above the caption.

- GUI: the chips in a list field have the corners of the field (less the room between them) instead of round ends.

- GUI: the `watch` and the `poll` of a binding (a part of a `custom` channel, a state's `command`) are one field,
  "Program": the kind at the start (`watch` or `poll`, one or the other), then the line. Another kind keeps the line.
  `every` shows only for a `poll`. The help below it is the help of the chosen kind.

- GUI: a program and its arguments are one line, typed as in a shell (`notify-send 'Volume {value}'`), instead of
  a chip per argument. The program shows bold and the placeholders in color; a `{` offers the placeholders the
  program can take, and a quote that is never closed or a placeholder it can't take is underlined. A button's press,
  hold or LED that runs a program is one field: its kind (`run`, `launch`, `watch`, `poll`) at the start, which
  opens the list (another program keeps the line), then the line. The parts of a button are all as wide. This covers every program: `set`, `watch`, `poll`, `run`, `launch` and the `command` of a state.

- GUI: a `custom` channel without `targets` says what its bound parts control (e.g. "the fader and Mute name what
  they control in their own programs") instead of an empty list. A text field too long for its value shows the start
  (the program of a command) while it isn't edited.
- Documentation: `targets` are the things a `custom` channel controls; one target names a screen once, as `{target}`,
  instead of in every program. With two or more, Select's `next` switches.

- A `custom` channel runs its `poll` programs as soon as the program of a button's `run` ends, instead of after
  `every`. An LED with `poll` follows its button at once, e.g. one that shows whether the button blacked out a screen.

- Documentation: Troubleshooting explains why a program of a binding that needs the screen (e.g. `xrandr`) fails
  when the service starts before the desktop, and how to start the service with the graphical session.

- A control surface that comes back while the daemon runs (e.g. its USB cable was pulled) shows everything again at
  once, without the startup sequence, and its faders stay where they are. Each fader gets its value again, for a
  control surface that was switched off and on meanwhile.

### Fixed

- GUI: the countdowns of the page Slots ("Coming up", the hold of a slot, the seconds of its timer bar) change
  at once instead of fading through every second, which flickered.

- A fader pushed above `top_clearance` by hand stays where you left it while its value is at the top, as it
  does below `bottom_clearance`. Before, it moved back down to the clearance once let go.

- GUI: a fader dragged in Play moves the fader of the control surface along at once, not only when you let go.

- At every connect the daemon switches on that the X-Touch Extender reports faders that move without a touch
  (sysex `0C` of Mackie Control). Switched off, a fader in `touchless_faders` did nothing.

- A fader in `touchless_faders` fights the hand less: let go within 2 % of its value, it stays where you left it (its
  motor gets that place once), and after a glide its target isn't sent again. No touch lets go of its motor, so each target
  made it push against a hand on the fader.

- The top of a fader sits `[faders] top_clearance` below its end stop (2 % by default). The motor can't quite reach
  the end stop: sent there, it kept pushing, against the hand too. A fader pushed above it reads the top.

- A fader of a `custom` channel or of an entity of Home Assistant no longer follows the values on the way to the one
  it set: a `watch` that fades (a screen brightness) or a light with a transition moved the fader down and up again,
  with its motor pushing against the hand. For up to 2 seconds after a `set`, only the value it set counts.

- The strip of an `apps` channel stays lit with its volume while the channel is still present after its sound ended
  (its `absent_after`, `keep_while_visible`), instead of going dark with "idle" while its slot keeps it. The fader
  sets what the next stream plays at. Its media player closing (e.g. the window of a video) no longer drops the
  fader for a moment.
- An `apps` channel that a pool hands out (it has no slot of its own) stays on its slot as long as the channel is
  present, as documented: its `absent_after` and `keep_while_visible`. It went after `[pool.apps] hold`.
- The paused media player of an application leaves out the `apps` channels after the one that has it: Telegram's
  player no longer made `voip` present while Telegram has a channel of its own.
- A paused video in a browser keeps its `apps` channel present and its strip active also after the configuration was
  loaded again or the daemon started: the channel finds the paused media player by the names of its processes. The
  strips of `apps` channels keep their volume across a reload.
- An application whose stream has no application name and no binary (e.g. Telegram's notifications, played through
  OpenAL) is named by its node (`Telegram`) instead of the stream's generic name (`Playback Stream`).
- Holding the Solo buttons of the chord no longer runs their own `press` as well: on the strips of the chord, Solo
  acts when you let go of it, and not at all when the chord took it. Elsewhere a button without a `hold` acts as soon
  as you press it.
- GUI: the help of an option inside a binding (e.g. "Program" of a meter) was cut off at the right edge.

- GUI: the help of what a binding is (e.g. "between `min` and `max`") shows its code as code, not backticks.

- GUI: "Edit the channel" (and "Edit the pool") of a slot opens that channel on the page Channels, not only the page.

- GUI: an entry of `targets` shows its name as its title and its value below it, instead of "New".

- GUI: a command written as one string (e.g. `set = "sysctrl display ..."` of a binding) shows a chip per argument,
  split as the daemon splits it, instead of a chip per character. An argument of a command may come twice.

- The daemon paces what it sends to the X-Touch Extender: the device lost the end of a large burst, e.g. the
  colors and texts of the last strips at the start of the test of the control surface. A newer message replaces a queued older one
  for the same LCD line, colors, fader, LED, ring or meter.

- GUI: the options inside an entry of a list (e.g. a choice of `choices`) and inside a binding show their names
  again, left of their fields.

## [0.6.0] - 2026-12-08

### Added

- `switch_on_connect` on a choice of `choices`: when its output connects (e.g. Bluetooth headphones), the strip
  switches to it, and back to the choice before when it disconnects.

- `[faders]` sets how fast the motor faders glide: `glide` (milliseconds to a new volume, 100 by default) and
  `slow_glide` (to the bottom and after a connect, 300), on the GUI's page Extender under "Fader motion". The
  virtual device glides with the same times.
- `[faders] bottom_clearance` (2 % by default): a fader at volume 0 rests this far above its bottom end stop, so
  its motor no longer knocks against it when it starts. When the daemon stops, the faders still go all the way down.
- `[faders] ease_in` (50 ms by default): a fader comes up to speed over this time when it starts or turns around,
  instead of starting with an audible kick.
- `[device] lcd_top` and `lcd_bottom` put the text of each line of the LCDs at the left edge or in the middle. The
  top line, with the label of the strip, is centered by default; the bottom line stays left.

### Changed

- The even loudness of a channel stays as switched with its buttons (on or off, and the profile) after a restart of
  the daemon, until `loudness` or `loudness_profile` of the channel changes in the configuration.

- When a slot shows something else, its flash says why only when one state decides it (`gaming`, `not call`). For
  `present` or a combined condition, the bottom line stays empty instead of showing a cut-off text.

- `lit_when_idle` on an `apps` channel keeps its fader too: while no application of the channel plays, the fader
  stays at its volume, and the fader and Mute set what its next stream plays at. Without it, the fader still goes
  to the bottom.
- GUI: the boxes of Mumble and TeamSpeak on the page Voice chat compare the plugin in the client with the one of
  this version. The button says **Install**, **Update** (it stands out) or **Reinstall** (quiet), and the first
  step says which plugin the client has. The result of an install is a banner in its tone, with what is left to
  do in the client.

### Fixed

- A stream that goes into a loudness filter (e.g. when the daemon starts) no longer plays louder for a moment:
  it moves into the filter before it is raised to 100 %.

- A `custom` channel with a `watch` or `poll` no longer stops the daemon at its start ("no running event loop");
  only a reload started it before.

- A channel with `lit_when_idle` and a loudness filter (e.g. VoIP with `loudness = "on"`) keeps its fader too when
  its application quits, as long as a slot shows it: only channels without a filter did.

- A motor fader no longer clicks as often when it stops: the glide goes to within 4 steps of its target before it
  sends the target, not 48.

- Switching the profile of a sound card (`choices`, `profiles`) no longer pauses the media of browsers: a browser
  pauses when the output at the end of its sound goes away (also behind a loudness filter), so the daemon moves the
  default and the streams of the card to a short-lived null output meanwhile, and back to the new output.
- Select pressed quickly on a strip with choices ends on the choice the strip shows last: a switch asked for again
  while the card still switches is no longer lost, and one that a later press made obsolete is skipped.
- The fader of a strip with choices no longer jumps while the card switches to an output with another `max_volume`:
  it keeps the range of the output it still shows.
- A choice in another profile no longer turns its strip dark for a moment: while the card switches, the strip keeps
  its backlight, fader and volume, and takes no input until the new output is there.

## [0.5.0] - 2026-12-08

### Added

- An `apps` channel can play at an even loudness: `loudness = "on"` (or `"off"`, to start it switched off) runs the
  Autogain of LSP Plugins (`lsp-plugins-lv2`) as a filter of the channel in PipeWire. The applications play into it
  at 100 %, and the fader,
  Mute and the balance act on what comes out of it, so the fader keeps setting the volume. The meter shows the
  applications before the filter (`pre_fader`), or what comes out of it (`post_fader`). `loudness_profile`
  (`music`, `movies`, `speech`) says how it evens out the loudness; the action `loudness_profile` switches to the
  next one. `[loudness.music]`, `[loudness.movies]` and `[loudness.speech]` tune them (`level`, `max_lift`,
  `peak_cap`, `rise`, `fall`, `silence`), also on the page Loudness of the GUI's settings. The
  service has `KillMode=mixed`, so a stop ends the filters after the streams left them (`xtouch-daemon
  install-service` writes it anew). The action
  `loudness` switches it off and on, without moving a stream; when it turns on, the LCD names the profile. The filter is neither an output nor an application of
  any slot; when the daemon stops, the applications go back to the output at the volume of the fader, without
  pausing a video. See the guide "Loudness normalization".
- The plugins of Mumble and TeamSpeak even out the people in a voice chat: a quiet person comes up, a loud one goes
  down, each with an Autogain of LSP Plugins of their own, as the profile `speech` and `[loudness.speech]` say.
  Each plays 10 dB below the level of the profile, so Mumble doesn't clip; a channel with `loudness_profile =
  "speech"` brings the voice chat up after it. Their volume (the fader) comes on top. `[voip] leveling = false` turns it off. It needs `lsp-plugins-lv2` and
  lilv, and the plugins of this version: install them again. The bridge protocol has the command `set_leveling` and
  the capability `leveling`.
- A button can switch EasyEffects (the effects app for PipeWire): `press = { easyeffects = "effects" }` switches its
  effects on and off, `{ easyeffects = "preset", preset = "night" }` loads a preset, and `audio_sharing` and
  `microphone_monitoring` switch those. With `led = "press"` (or `led = { easyeffects = ... }`) the LED is lit while it
  is on, and follows a press at once. On a channel and in `[controls]`. The daemon talks to the socket of a running
  EasyEffects and never starts it. With the Autogain plugin this is a loudness normalization of all outputs on one
  button: see the guide "Loudness normalization".
- GUI: a step of the start that takes longer than 1 s shows on the splash screen under the version until it is done
  (e.g. "Reading the sound server"), and the log names it with its time. A slow start says what it waits for.

### Changed

- An application that an `apps` or `auto` slot holds after it stopped (`hold`) keeps its fader: the strip stays
  lit, and the fader and Mute set what its next sound plays at, also after `hold` and on another strip. A
  notification sound, which ends before you reach the fader, can be turned down that way.

### Fixed

- The loudness filters start again at once when PipeWire restarts. They kept running without their sinks before,
  and the channels played without them until the daemon restarted.
- `mumble-plugin --install` and `teamspeak-plugin --install` of a git clone install the plugin built from its sources,
  not the one of a release that is installed too, which may speak an older protocol.
- GUI: the first start after an upgrade took 8 to 16 s on ZFS, behind the splash screen. Qt compiles the QML of the
  window again then and wrote it to `~/.cache`, which is slow there. It keeps it in the runtime directory now
  (`$XDG_RUNTIME_DIR`, in memory): about 1 s, also the first time.
- GUI: a panel (Device, Log) whose handle you let go jumped back to its size before the drag and grew to where you
  dropped it. It stays where you dropped it now.
- A strip you mute shows its meter dark at once. Before, the meter of an application or an input fell for about
  2 s, because the daemon sent no level for it, as it does for an end of the audio.

## [0.4.0] - 2026-12-05

### Added

- GUI: a bar asks you to close the GUI and open it again when the window runs older code than is installed, e.g.
  after an upgrade of the package. It asks too when the daemon runs the file but the window finds problems in it.
  Before, the window showed problems for options of the newer daemon. From a git checkout, the window and Restart
  also notice a change of the code, not only of the version.

- `[behavior] mute_led`: how the LED of Mute shows a muted strip on every strip, `"on"` or `"flash"`. A channel, a pool
  or a place may still have its own `mute_led`.
- `[behavior] follow_focus` (on by default): the window you switch to brings its application onto a strip of its pool
  (`apps`, `auto` or a pool of your own), if it plays but waits without one. It needs X11.
- A pool of applications of your own on one slot can cycle through its applications: `[controls]` with
  `select = "next"`, or `encoder = "pick"`, shows the next one. Mute mutes all the applications of the pool that play. With
  `[pool.games]` on one slot, every game goes to the same strip at its own volume.
- `xtouch-daemon status`: what the running daemon shows on each strip now (the slot, the LCD, its color, the fader,
  the meter, the ring, the LEDs and what each control does), its connections, the mode and the states that are on.
- `--json` for `check-config`, `list-devices`, `list-apps`, `status`, `mode`, `why` and `simulate`: one JSON object
  instead of the text, for scripts and coding agents. `check-config --json` prints a mistake as `"valid": false`
  with the error, and exits with 1.
- GUI: a splash screen with the name and the version shows from the start until the window shows. The first start
  after an install can take several seconds with nothing on the screen before. Its eight strips play the startup
  sequence `show` while the line of colors under the name turns, and it stays at least until `show` is over. It opens
  from a line across its middle and closes back to one. It is a window of Tk, which shows before Qt is loaded; the
  package `xtouch-daemon-gui-bin` depends on `tk` for it.
- GUI: it logs how long its start took, in parts (Python, the modules, Qt, the QML, the first frame), to its standard
  error. It logs its other messages from the level INFO on there too.
- The daemon notices a fader whose touch sensor seems broken. If a hand moves it 3 times in a row without the
  X-Touch Extender reporting a touch, the daemon logs a warning. The GUI then shows a banner over the virtual device,
  with a button that adds the fader to `touchless_faders` and saves the file. A touch of the fader takes the warning
  back.

### Changed

- GUI, popover Sound server: the default output and the default input stand out in the color of the accent, with
  "default" behind their names (it was a gray "(the default)"). The inputs have a red bar and count, apart from the
  outputs.

### Fixed

- A strip of applications gives every new stream its volume. A game whose streams started at 0 %, one after the
  other, got 0 % from its third stream on: the strip took the 0 % the sound server still reported for the first one,
  before it confirmed the new volume.
- A muted strip of applications mutes a new stream too: a muted game that starts again stays silent.
- Mute pressed twice quickly unmutes again, and Select as `default` pressed twice quickly goes on to the next
  sound device. The second press acted on the state before the first one, which the sound server had not reported
  yet.
- GUI: the highlight under the mouse (buttons, rows, ...) fades in and stays. It flashed light gray and went
  nearly away again while the mouse stayed: the fade went from the opaque color of the control to a see-through layer.
- GUI: after the file changed on disk, the status line says "Reloaded config.toml, which changed on disk." with the
  name of the file. "read it again" read like an instruction, though the window had read it already.
- GUI, Device: the tooltip of a strip shows again while the daemon runs. Each change of the strip (its meter, many
  times a second) started the delay of the tooltip over, so it never showed. It shows under the mouse now, not below
  the strip. A tooltip keeps its line breaks.
- GUI, Device, Play: the tooltip of a control that does nothing at the moment says so (e.g. "Rec does nothing right
  now."), instead of only what the mouse does with it. With a daemon before 0.3.0, which doesn't tell what the
  controls do, it stays as before.
- GUI: tooltips color the words of the configuration (state, mode, channel, pool, slot, ...) and set the controls in
  bold, as the help of an option does, and use its smaller font. The tooltip of a strip colors the name of what it
  controls like a channel, e.g. "Buds" in "The volume of Buds." (the daemon tells the name with the strip, as `name`).

## [0.3.0] - 2026-11-30

### Added

- GUI, Settings → Extender: the startup sequence and the shutdown sequence each have a preview above their options.
  All 8 strips play the sequence picked (`instant`, `sweep`, `curtain`, `show`) at its pace, over and over, as the
  daemon runs it on the device; a change to an option plays it from the start.
- GUI, Settings: icons before the entries of the navigation and before the name of each option.
- GUI: the windows Device and Log have a header again, as before the Qt Quick window: drag it to a side of the window
  to move the panel there (a picture of it follows the mouse, and the panels make room as they will be after the
  drop), or out of the window to open the panel in a window of its
  own. Its buttons do the same without a drag: a menu of the places, a window of its own and back to the side it was
  at, and hide.
- GUI, Play: the tooltip of a control (the encoder and its ring, a button, the fader) tells what it does on that strip
  right now, e.g. "Mutes Spotify; again unmutes it.", above what the mouse does with it. The daemon writes the line
  (the code that acts describes itself) from the configuration that runs on the strip, with the controls of its slot
  (`[controls]`), and tells it in the live view (`controls` of a strip state), for the control surface, Simulate and the
  preview alike; a daemon of an older version tells none, and the tooltip stays as before.
- GUI, page Slots: the handle between the cards and the inspector keeps its place for the next start, as on the pages
  Channels and States.
- GUI, page States: a bar for each quarter of an hour of the last day shows how long the state or mode was on (in its
  color) and off (in gray); the mouse on a bar says it in minutes. The daemon keeps the changes of each state of the
  last day in memory and tells them in the live view (`history` of a state).
- The startup and shutdown sequences have options for their pace, each for itself and separately for the startup and
  the shutdown: the delay between the strips of `sweep` (`startup_sweep_delay`, `shutdown_sweep_delay`) and between
  the pairs of `curtain`, and the delay, the step of the light and the height of the faders of `show`
  (`startup_show_delay`, `startup_show_step`, `startup_show_fader`, ...). The GUI shows only those of the chosen
  sequence, under it. See [General settings](docs/configuration/behavior.md#the-pace-of-a-sequence).
- GUI, Play: what the mouse can take glows under it (the knob, an LED of the ring, a button, the fader), with a tooltip
  of what a click, a drag and a hold do. While a drag turns the encoder, ticks around the knob show its steps and a
  pointer passes one per step.
- `mute_led = "flash"` makes the LED of Mute flash while the strip is muted, instead of lighting it: on a channel
  (e.g. your microphone), a `person` channel, `[pool.people]` and the other pools, or a place of a slot. The GUI has it
  under Buttons, and its preview of the buttons shows Mute flashing.
- GUI: a channel with sound has a small animation after its name on the page Channels and after its chip on the cards
  of the slots: three bars for an output and applications, a spreading ring for an input, a breathing dot for a
  person who talks. Playing something shows which channels take it, also those that no slot shows yet. The daemon
  tells the channels with sound in the live view (`sounding`).
- A state can follow a program of your own: `command = { watch = "..." }` or `{ poll = "...", every = 5 }` in
  `[state.<id>]`. The state is on while the newest line the program printed is `on`, `1`, `true` or `yes`; any
  other line, and a run of `poll` that fails, turns it off. The GUI has it in the menu Add source of the page
  States. See [States and modes](docs/configuration/slots.md#states-and-modes).
- A TeamSpeak 3 plugin (`integrations/teamspeak`, TeamSpeak 3.6 and later) for the strips of people: the people of
  your channel in the shown server tab, who talks and how loud, the fader for TeamSpeak's own volume of each person
  (100 % is 0 dB, 200 % is +6 dB; a volume changed in TeamSpeak moves the fader) and Mute for TeamSpeak's "Mute
  Client" (a mute set in TeamSpeak lights the button). `xtouch-daemon teamspeak-plugin --install` copies it into
  `~/.ts3client/plugins`, building it first in a checkout; the build downloads the headers of TeamSpeak's plugin SDK
  once. Releases have it in `/usr/share/xtouch-daemon/`. See the [TeamSpeak guide](docs/guides/teamspeak.md).
- GUI: the page Voice chat has a box per voice chat client, Mumble and TeamSpeak, each with whether its plugin is
  connected, the steps of its setup and its install button ("Install TeamSpeak plugin" copies the plugin into
  `~/.ts3client/plugins`). A client that is not installed gets one line.
- A JSON Schema of the configuration, published with the documentation and printed by `xtouch-daemon schema`. The
  example configuration points to it (`#:schema`), so editors with a TOML language server (Taplo, Tombi) complete the
  options, show their help on hover and mark mistakes while typing.
- A JSON Schema of the voice chat bridge, for plugins of other clients than Mumble: published with the documentation
  (`voice-chat-bridge.schema.json`) and printed by `xtouch-daemon schema --bridge`. The daemon reads and writes the
  lines of the bridge with the same models, so the schema can't drift from what it takes.
- `xtouch-daemon test`: after the sweep every strip answers its own controls, so each output of the device can be
  checked by hand: the meter follows the fader, a button steps its LED through on, flashing and off, the encoder
  changes the position and the mode of the ring (also with the two LEDs at its ends), the color of the LCD and the motor
  fader, and the LCD shows the last input. While the daemon runs, the command asks it to run the test, instead of
  failing because the device is taken.
- GUI: "Test the device" in the window Device runs the same test in the daemon, with the device drawn next to it and
  a bar that says what each control does. The slots go on meanwhile and show on the device again when the test ends.
- GUI: View → Log (Ctrl+L) shows the log of the running daemon, the service or one in a terminal: colored by level,
  with a filter for the level, a search that marks its matches, and Follow, which keeps the latest records in view.
  The daemon keeps its last 1000 records for it.
- The daemon takes a changed configuration file by itself, a moment after the file stopped changing, like a reload
  (`systemctl --user reload xtouch-daemon`, which still works): a file with errors is logged and the current
  configuration stays. A file that is gone changes nothing.
- GUI: when the device is plugged in while the daemon drives the virtual device, a bar above the drawing says so and
  switches to it: "Switch to it" turns `[device] virtual` off and saves, "End the trial" ends the daemon of "Try
  without a device". The daemon looks for the device every 2 seconds meanwhile and logs when it is there.
- Bindings and custom channels:
  - Every part of a strip (fader, encoder and its ring, the second line of the LCD, the color, the meter, each
    button's press, hold and LED) does what its channel type says, unless the channel binds it to Home Assistant
    (`"homeassistant"`) or to programs of your own. A channel without bindings works as before.
  - A fader or an encoder takes a value that programs set and watch
    (`fader = { set = "...{value}", watch = "...", min = 0.1, max = 1.0 }`), e.g. the brightness of a screen. `lcd`,
    `color`, `meter` and an LED take a `{ watch = "..." }` whose lines they show. A press or a hold takes
    `{ run = "..." }`. A fader bound away from the volume gives the volume to the encoder. The new option `lcd` is the
    second line of the LCD.
  - `poll` instead of `watch` runs a program to its end every `every` seconds (10 by default) and takes the last line
    it prints, e.g. `lcd = { poll = "date +%H:%M", every = 10 }`. It works wherever `watch` does: a value, `lcd`,
    `color`, `meter`, an LED, `present` and `[controls]`. Only one run is on at a time; a run that takes longer than
    `every` is stopped. A part takes `watch` or `poll`, not both.
  - With `[mqtt]`, each part in Home Assistant has an entity of its own, and a bound value is a number there too.
  - Custom channels (`type = "custom"`) replace the `command` channels of the development branch: a strip with no
    defaults, every part it uses bound. `targets` switch what it controls (Select's `next`, `{target}` in the
    programs), `together` sets every target at once, and `present` watches whether the channel is there. An absent
    custom channel on a slot that keeps it is dark ("off") and does nothing. `check-config` lists the programs per
    target.
  - Places and the built-in pools take the words of a part only: a binding belongs to the channel, or to `[controls]`.
    The applications and devices a place shows have no entities in Home Assistant. A pool of channels takes no options
    at a place: its channels bring their own look. `rec = "muted"` at a place sets the LED only; the press stays the
    channel's. GUI: the form of a place ("Look in slot 3") shows the value of each unset option, from the channel or
    the pool ("As on the channel: red"). A line at the top says that the parts are set on the channel, with "Edit the
    channel" (or "Edit the pool").
  - An option of a binding outside of one (e.g. `set` on a custom channel) says so in the error.
  - `[controls]` can give the fader or the encoder of any slot to the value of a custom channel
    (`{ channel = "screen" }`) or to a value of its own (`{ set = "..." }`), and a button to a program
    (`{ run = "..." }`). It claims the meter, the color, the second line of the LCD and the LEDs of a slot too, with
    Home Assistant or a `watch`, e.g. `8 = { meter = { watch = "cpu-load --watch" } }`: slot 8's meter shows the CPU
    whatever the slot shows. `select = { led = { watch = "..." } }` claims only the LED; the press stays with what the
    slot shows. When `when` stops holding, the slot shows its own parts again. GUI: "Controls of slot 3" on the
    page Slots edits them: one entry or a list, each with the fields of the page Channels, `when` and `id`.
  - Simulate in the GUI and `xtouch-daemon simulate` run the `watch` programs, never `set` or `run`. Parts in Home
    Assistant look as while Home Assistant is not there, and the situation alone says whether a custom channel is
    there.
  - GUI: a bind button next to the fader, the encoder, the LCD, the color and the meter binds them to Home Assistant
    or to a program, with the options of the program under the part. The lists of a button on a channel take
    `run: ...` and `watch: ...`.
- Entities of Home Assistant, read and set through its API (`[homeassistant]` with `url` and a long-lived `token`,
  `token_file` or `token_env`):
  - `lcd`, `color`, `meter`, an LED and `present` take `{ entity = "sensor.cpu_temp", attribute = "..." }`: the LCD
    shows the state with its unit, the color follows a light (dark while it is off) or a color name, an LED is lit by
    `on`, `open`, `playing` and `home`.
  - A fader or an encoder takes `{ entity = "light.desk" }` and sets it: the brightness of a light, the volume of a
    media player, the position of a cover, the percentage of a fan, a `number` or an `input_number`. Any other entity
    or attribute takes `service` and `data` with `{value}`. After a service call that failed, the fader goes back to
    the value of the entity; after one that worked, it stays until the entity reports. It gets no entity of its own
    over `[mqtt]`.
  - A press or a hold takes `{ service = "light.toggle", entity = "light.desk", data = { ... } }`. It sends its
    data as it is: `{value}` in it is an error.
  - They work on channels and in `[controls]`. Without `[homeassistant]` they are errors at their place; an entity
    Home Assistant does not have is a warning in the log. While the daemon is not connected, the parts show nothing.
  - The daemon connects only while the configuration uses entities. After the connection broke, it tries again after
    1, 2, 5, 10, 30, then every 60 seconds. A refused token is logged and never sent again: a reload connects again
    only with another token. Simulate reads the entities and calls no services. The status line of the service says
    when the connection comes and goes.
  - GUI: "An entity" in the bind button of a part shows its options under it: the entity with suggestions of what
    Home Assistant has (its domain's icon, its name and its state now; filtered as you type, picked with the keyboard),
    its attributes, and what unset options do by its domain (e.g. "default: 255, of a light"). A press or a hold takes
    `service: ...`, an LED `entity: ...`, with their options below the list. A line says why a field has no
    suggestions, with a button to the settings. The page "Home Assistant API" tests the settings (the version and
    the entities of Home Assistant, or a refused token, an address where nothing answers) and shows the daemon's
    connection, which the connections of the service list too. The previews of the controls show entities. The
    window reads the entities with the token in the editor: with `token_env` it needs the variable too.

### Changed

- GUI: the window opens pages and forms faster. A detail of an option (its help, its problem) and its reset button are
  made when they first show. The first open of the page Channels takes about a third of the time.
- GUI: the window stays responsive while a page or a form opens for the first time. A page or a form builds over
  several frames instead of in one block (the longest stop is about 20 ms, not 140 ms for the page Channels), and a
  skeleton of bars shows in its place when that takes longer than a tenth of a second. A fast build shows no skeleton.
- GUI: the window is new, built in Qt Quick, and everything in it moves. A value, a color or a text that changes
  animates to its new one; a row that comes or goes (a candidate, a problem, a field) grows or shrinks while the rows
  around it slide along; a page fades into the next; the cards of the slots and the forms keep their place while you
  edit. What it does stays as it was. What is different: the windows Device and Log move through View → Device at and
  View → Log at (above, under, left, right or a window of their own) instead of by their title bars, and the
  dependency on qt-themes is gone. The AUR package `xtouch-daemon-gui-bin` needs `qt6-declarative` (Qt Quick). Select and Play are one switch, whose fill slides to the one that is on; so is Preview in the footer. A scroll
  bar shows while there is more to scroll to, and a second click on a pill (Sound server, Service, the mode) closes its
  popover. The lists of the pages Channels and States are on a card, with their buttons, which are never cut off.
  Resizing the window stays smooth, also after all pages and forms were made. A page switch is quicker: the page left goes at once and the new one fades in. A page or form that is still being built shows its placeholder until all of it is made, instead of a part of itself that grows. A page opens at its full height: the parts shown in it are there at once, and only move when they change after that. This holds for every page, form and section (Settings > Behavior grew in too). A form that is picked keeps the height of the one before until it is made, instead of being cut short. In a narrow slot card the chips cut their text at the end instead of reaching past the card. A chip with room is never cut (its width was a fraction of a pixel short). The overview of the slots says why a dark slot is dark with every candidate it passed over ("Dark: game if present doesn't hold; apps and people have none left"), with all pools in their color; the number of candidates moved to the tooltip, with each step in full. Closing the window no longer logs a warning about the items of the menu of a bound option. The list of a drop-down is as wide as its widest entry, and narrow again when the box gets narrower (a binding loop kept it wide and warned in the log). A chip of a list field sits in the middle of the line of its field, and its cross is round inside it. The counts of the sound server in the footer sit in the middle of their pill. Read again sits beside the heading of the popover of the sound server. "Playing on" and the pill of what the mouse plays on stand together. The path of a slot in its inspector reads `Slot 3: 1 games › 2 apps`, with a chevron icon between the candidates. The pills of the drawing say each thing once: "Live" beside "Virtual device" while the window hosts it, and "Virtual device off" (a click has the button that opens it) instead of "Live · virtual device not running · Open it". Its candidates are outlined as buttons; the one picked in the color of the channel. Hiding the names of the pages makes the rail of the pages narrow again (it kept its width). Only a card that can be clicked (a slot card) shows a line under the mouse. A slot card has only + now: Remove is beside the heading of the candidate picked in the inspector, and removes only a candidate that is picked (the bin on the card removed the last one when none was). The chips of a list field are inside one box drawn like a text field, and the place to type fills the rest of their last line, so the field no longer moves as chips are added; Backspace in the empty field removes the last chip. The icons of the pages Slots, Channels and States on the rail have the colors of slots, channels and states again. A page starts as far from the rail and from the top as the first button of the rail (the page Slots had three times that room above Simulate, Settings more beside its list), and a column that scrolls leaves room after its last card. The list of Settings is as wide as its longest entry. The placeholder of a page that is still being built has a wave running down its rows, so it is plain that something is coming. The button that binds a short choice (the link beside Encoder) sat on the drop-down; it is beside it now. The window now logs what Qt warns about to the log of the GUI instead of printing it, and closes without
  errors.
- GUI, page Slots: the rail of a slot card always ends in "nothing to show", the dark strip, as its last option
  (dimmed while a candidate above shows something), so a card keeps its rows when its strip goes dark or lights up.
  A stack that ends in `-` has none: `-` is nothing itself.
- The daemon looks for the virtual device every 0.1 seconds instead of every 2 (the X-Touch Extender: still every 2
  seconds). Play in the GUI, which opens the virtual device, starts right away instead of after up to 2 seconds.
- GUI: changes move instead of jumping. A pill, button or row that changes its color fades to it, the pages of the
  window Configuration and the panes of a page fade from one to the next, and the states and the what-ifs of Simulate
  grow and shrink when Simulate opens and closes, while the cards move along. On a slot card only the rows that
  change fade, at their place; the others stay still. A what-if of Simulate no longer blanks the cards or its own
  panel for a moment.
- GUI: the pages sit closer to the rail of the window Configuration (12 pixels instead of 24).
- GUI, Simulate: it starts from reality, as the daemon tells it in its live view: the mode, the states that are on,
  the channels that are absent (e.g. the voice chat while Mumble doesn't run), the pools with members and the number
  of people, applications and devices. A what-if that differs from reality has a frame in the accent color instead of
  a blue background.
- GUI: the pill next to Save and apply says "Saved, running" instead of "Saved, on the device": the daemon runs the
  file, the control surface keeps nothing.
- GUI: the pill of the sound server and its popover follow the sound server: an application that starts or ends, or
  an output that comes or goes, shows at once, also in the open popover. The button beside the pill is gone; the
  popover still has Read again.
- GUI, Simulate: the what-ifs are a panel above the cards that wraps, grouped into mode, states, channels and pools,
  instead of a row that scrolls, its edges in line with the cards and the right pane. A dot before each name says
  what it is now, like the dots of the candidates (green and filled: on or present; a ring: off, absent or empty),
  and the tooltip what a click changes. The mode is as wide as its longest name. Starting and ending Simulate lays out
  the page at once, without a frame at the wrong height. `people`, `apps` and `devices` are their number of members only; the
  buttons "people fill" and "apps fill" are gone, as a number up to the slots does the same.
- GUI: the pill of the sound server in the footer shows icons with numbers (a speaker for the outputs, a microphone
  for the inputs, a play icon for the applications) instead of words; its popover has the same icons before the
  outputs, inputs and applications.
- GUI: the settings of the MQTT broker (`[mqtt]`) and of the API of Home Assistant (`[homeassistant]`) share the
  page "Home Assistant", one below the other.
- GUI: an unbound `lcd` says what the second line of the LCD shows for the type of its channel, e.g. "the volume, e.g.
  46%, or muted; off while the output is not there", instead of "what the type shows". The configuration pages say so
  too.
- GUI: the popover of the mode explains modes at its top, and its row of the mode says only how it was picked. The
  states follow under a heading of their own, "States", so they no longer read as more modes.
- GUI: the header is gone: the pill of the service is at the right end of the menu bar, so the drawing and the
  configuration get its room.
- GUI: the pill of the mode is over the middle of the drawing; it moves aside only where the bar has no room for it.
- GUI: the default of an option and its "Learn more" link are on a line of their own under its help, in the same place
  under every field, a little apart from the text. A part left unbound (e.g. the LCD of a channel) says "not bound"
  and has its default there too, instead of "default: …" in the place of a field.
- GUI: the drawing of a part on the page Channels is flush with the title of its card, in a narrower column.
- GUI: the bar of the virtual device the window hosts is now the pill "Virtual device", next to "Live", with how it
  is connected. Its popover unplugs and plugs it in, switches it off and on, closes it, and breaks the touch sensor of
  faders, a switch per fader that leaves the popover open. "Restart" there restarts the daemon that drives it (the
  service or the one of "Try without a device"), so its shutdown and startup sequences show on it.
- GUI: the page Slots picks a slot or a candidate, or nothing. A click on a card beside its candidates picks the slot
  alone, a click below the cards or on the drawing of the control surface beside the strips picks nothing. Before,
  nothing could undo a pick. The card of the slot picked has an outline, and the drawing selects its strip, also when
  a candidate is picked on the page. The window opens with nothing picked: an overview of all slots (what each shows,
  its candidates and problems) takes the place of the inspector, which showed slot 1 before.
- GUI: on the cards of the page Slots, the backlight color of the LCD is a small square inside the chip of what a
  candidate shows, instead of a tiny LCD after the row; the rows get narrower. Picking a slot no longer scrolls the
  cards sideways to their right end.
- GUI: the rows of a card that are no candidate can be picked too: "nothing to show: the strip is dark" at the end of
  the rail, and `auto (no entry)` of an empty slot. They pick the slot, and the inspector says why the strip is dark
  or what it shows without candidates. A dark strip of the drawing picks the end of its rail.
- GUI: a number field that is not set shows its text in gray, like the placeholder of a text field. `absent_after`
  of a channel shows its default, 3, instead of "default: not set"; `delay_off` of a state shows the default for its
  kind (3, 10 for a mode, 0 with `when`). A number whose default depends on something else says "not set", and its
  help says what applies.
- GUI: the pages reach the right edge of the window: the scroll bar of the right pane sits at the edge, without unused
  room beside it. The drawings of the parts on the page Channels have round corners and a thin edge.
- GUI: the path of candidates in the inspector ends in `● dark` while the strip is dark, and a click on the candidate
  picked picks the slot alone, on the card too. Ctrl+Up on the dark end of a rail no longer moves the pick.
- GUI: a drop-down list that shows its default (or the value of the channel) shows it in gray, like the other fields.
  The SELECT printed under the drawing of the buttons is no longer cut off.
- GUI: the pill of the sound server moved to the footer, and the row above the pages shows only on the page Slots
  (for Simulate and the states): the other pages start a row higher.
- Documentation: the hardware is "the control surface" (the physical one where the virtual one is the other choice),
  and a fact of the model names "the X-Touch Extender". "The X-Touch" meant the Extender, but it is the bigger desk
  with 9 faders, which the daemon doesn't need; a test fails a page that says it alone. Claims that the code
  contradicts are fixed, e.g. the Rec LED is lit on the strip that is recorded (not on every strip), `toggle:` sets a
  state to the opposite (not always on), `check-config` without a file checks the example configuration, and only
  `run`, `check-config`, `list-apps`, `test` and `gui` take `-c`. The pages "Without a physical control surface" and
  "General settings" have new titles.
- Documentation: a quarter shorter (52,000 words to 40,000), with each topic explained on one page and linked from
  the others. The front page now routes ("I want to ... go to ...") instead of answering everything. Checked with
  blind research: 28 user questions (`scripts/doc-questions.json`, their answers checked in the code), each answered
  by a reader that has only the pages, their navigation and links (`scripts/doc-research.py`). All 28 answers stay
  right; a reader needs 27 % fewer words for one.
- Documentation: one word for one thing. "The device" meant the X-Touch on one line and a sound device on the next;
  now the hardware is the X-Touch, and a sound device is an output or an input (the names of the configuration and
  the labels of the GUI stay). Each detail has one home: the front page, Concepts and Getting started explain the
  idea with one example, the configuration pages have the options and their defaults, the reference the rest. A
  test fails a page that says a bare "device". AGENTS.md has the word list and the levels.
- Documentation: the pages for users are rewritten for someone who reads them for the first time: full sentences,
  each term explained with an example the first time it appears, examples that say which part is which. Each page
  was checked with a cold read: `just cold-read docs/<page>.md` (`scripts/cold-read.sh`) has a reader that knows only
  the front page, Concepts and the page explain it back and report where it stumbled. Over the 26 pages, the
  passages that lost the reader went from about 46 to about 14. AGENTS.md has the rules ("Writing docs").
- For developers: the running daemon is the package `xtouch_daemon.daemon` (was `runtime`), its lifecycle the module
  `daemon/lifecycle.py` (was `runtime/daemon.py`); the tests moved to `tests/daemon/`. No change in behaviour.
- Documentation: pictures of a strip and of its parts (encoder, LCD and its colors, meter, buttons, fader), drawn as
  the GUI draws them, beside the text of Concepts, the pages of the parts of a strip, custom channels, `[controls]`
  and the hardware. `just screenshot` renders them to `docs/images/controls/`. The page GUI is split into shorter
  sections, with tabs, tables, notes and the keys drawn as keys; Slots has a section Places.
- Voice chat bridge: plugins of several voice chat clients can be connected at once, one per client (the `client`
  of their state lines). The strips show the people of all of them, each strip with what the client of its person
  can do, and commands go to the plugin of that person. When a plugin goes, only the people of its client go. Another
  plugin of a client that is connected is still refused, now with `{"error": "another mumble plugin is connected"}`
  at its first state line. The GUI lists each client with its channel; the state `voice_chat` is on while any of them
  is in a channel. The protocol stays version 1.
- GUI: the menus Add of the pages Channels and States, and Add source of a state, say under each entry what it does
  on the device, with its icon and its title in the color of what it adds, in groups: the types of channels, the
  devices of the sound server ("Outputs" and "Inputs") and the pools; the kinds of states and the starting points
  ("In a call", "Gaming").

- `[device] startup = "show"` and `shutdown = "show"`: one wave runs across the strips, light and faders together.
  Each strip turns white, its ring fills up from the left (the two LEDs at its ends last), its meter goes up and its
  buttons light up from the top; then all of it goes off again the same way. Its fader rises with the light and falls
  with it, at startup to its value, at shutdown to the bottom: two smooth moves per fader. The startup takes about
  1.1 s, as before; the faders no longer come up after it.
- GUI: while the daemon runs without the device ("Live · not connected", also while it waits for the virtual
  device), the strips of the drawing are dark: the drawing is the device, and there is none.
- GUI: the pills that open details (the service, Live, the mode, the changes, the sound server) work with the
  keyboard: Tab reaches them, Space or Enter opens the popover, Tab goes to its buttons, and Esc closes it and puts
  the focus back on the pill.
- GUI: the window handles the events of its widgets in one filter instead of four: a new theme takes about a sixth
  less time.
- GUI: the window opens about four times as fast: the page Channels builds the form of a channel type the first time
  it shows, not all of them at the start.
- GUI: in a wide window a field beside its name is at most 640 px wide, and its reset button stays right after it, at
  the same place in every row; the help below is as wide.

### Fixed

- GUI, States: the sources of a state and Add source are in a box of their own, so it shows where they start and
  end; the first row of a form has no line above it when the rows before it are hidden.
- GUI: an empty list field (e.g. `tags`) says "Type to add…" instead of "Add… ()"; it adds what an empty list means
  only where there is something to say, e.g. "(default: …)".
- GUI, Channels: the previews of the parts of the strip (‹ and ›) draw each step again after a channel of another type
  was open; before, the drawing stayed on its first step while the caption changed.
- GUI: the thumb of a row of buttons (Select and Play, the place of the preview) and its gray under the mouse fill the
  frame evenly: a pixel inside its border, with corners as round as the frame's.
- GUI, Play: a drag on the encoder stops at the end of the balance (100 % left or right), and dragging back turns the
  balance back at once. The pointer on the knob points at the LED where the lit part of the ring ends, so it lines up
  with the ring and no longer drifts away from it on a fast drag (a centered balance is at the top).

- GUI, page Slots: the cards no longer lose the dot of the candidate the device shows (and the dark strips) while the
  preview in the GUI starts, for example after you add a candidate. They keep the device's slots until the virtual
  twin tells its own.
- GUI, page States: the window gave the page no connection to the daemon, so the dots of the list, the live text, the
  buttons of the override and the bars of the history stayed empty. They show what the daemon tells now.
- GUI, Simulate: a click on a what-if no longer scrolls the cards when they are scrolled to the bottom, and the
  what-if keeps the focus. A fade ends when its widget changes its size, so a card that grows no longer shows its old
  rows over the new ones. The rows of a slot card that change fade through the card (the old ones out, then the new
  ones in) while it grows or shrinks, instead of showing both texts at once.
- A paused media player keeps its application on its slot again: a browser ends the stream of a paused video a few
  seconds after the pause, and the slot let go of the channel or the application. Now the application counts as
  playing while its player stays paused, until it is stopped or closed. The daemon reads which players are paused
  when it lists them, every 2 seconds.
- The ring of the balance showed its end from 90 % on, so turning towards the end LED in the GUI stopped short of
  100 %. Now four LEDs split the way to the side and the fifth lights only at 100 %, with the two LEDs at the ends of
  the ring.
- GUI, Play: a press on an LED of the ring turned the encoder at once, so a drag or a hold near the knob turned it
  towards the LED instead. Now a click on an LED turns until the ring lights it, a hold turns on after a moment, and
  a drag that starts on the ring turns it like the knob. The LEDs at the ends could not be aimed at: they now mean
  "all the way".
- GUI: the window Log can be made as low as its bar and a line of the log; it kept a few lines of height before.
- `apps` and `auto` kept an `apps` channel without a slot for the `hold` of the pool after the channel was gone by
  its own `absent_after`: a slot like `["browser if present", "apps"]` showed the browser through `apps` for two
  more seconds (in the look of that candidate) before it went dark. The pool takes such a channel only while it is
  present now.
- GUI: the dot of a candidate in the path over the inspector sits on the middle of its text, not low.
- GUI: a popover cut the last line of a longer text, measured before the font of its style applied.
- Documentation: a changed `[device] name` or `virtual` is reloaded (the daemon switches to the other X-Touch), the
  pages said it needs a restart; only `fader = "homeassistant"` needs `[mqtt]`, not every binding; the pages quoted a
  message the GUI doesn't show ("The device does not run the saved file yet"; its pill says "Not on the device
  yet").
- Documentation: facts that did not match the program. The example on the front page lacked the `label` that an
  `apps` channel needs. A channel that no slot names still goes into the pools `apps`, `people` and `auto` unless it
  has `in_pool = false`; the pages said it never does. `xtouch-daemon test` runs through the running daemon, the
  service needn't be stopped. The meters need PipeWire (`pw-record`), PulseAudio alone is not enough.
  `meter_point` takes `"pre_fader"` and `"post_fader"`. `init-config` refuses an existing file unless `--force`.
  `-c` belongs to each command, not to `xtouch-daemon` itself. The GUI's service pill says "unavailable" when
  systemd can't be asked, not when the daemon runs without the service.
- `xtouch-daemon mumble-plugin --install`: its help said it opens Mumble's installer; it copies the plugin into
  Mumble's plugin folder.
- GUI: the mouse on a title of the menu bar after a menu was closed no longer ends the GUI (it asked the menu that
  was already gone).
- Voice chat bridge: a line with `capabilities` that is not a list (e.g. `null`) is ignored and logged, like other
  lines that are not the protocol. Before, it ended the connection of the plugin.
- Docs: the page of the voice chat bridge said that a new plugin replaces the connected one; the daemon refuses it.
  The page now also explains `pre_fader_level`.
- GUI: when the daemon ends the preview on the device (e.g. another window previews there), the window says why for
  as long as the preview stays in the GUI. The answer of the daemon to the preview in the GUI cleared the message at
  once.
- GUI: an error in the window no longer ends the program with a core dump (e.g. one while it was built): it is
  logged, the status line says it, and the window goes on.
- GUI: Ctrl+C or SIGTERM no longer crash the GUI while the window is built or draws: they close the window from its
  event loop, which asks about unsaved changes, and do nothing while a dialog asks already.
- GUI: a new zoom while "Try without a device" runs no longer crashes the GUI when that daemon ends: the window
  before the zoom let go of it.
- GUI: a menu or popover whose button goes away while it is open (e.g. the menu "Broken touch" of the bar of the
  virtual device when the device closes) closes with it. The next click crashed the GUI.
- GUI: a form wider than its pane (e.g. a channel in a narrow window) is laid out once. The pane made its content as
  wide as the rows with their names beside their fields wanted, and at that width they asked for it again: a new
  theme took up to 15 s, or did not end.
- GUI: after a new theme, the parts of a page that were hidden (e.g. the options of a section that is not in the file)
  show its colors too: their help kept the colors of the theme before. They also no longer stay in memory after the
  window of a zoom closed.
- GUI: the test of the broker always ends with a result. A host that is no name (e.g. `.bad..host`) left the button
  at "Connecting to …" for good; a test started again while one ran showed the older result last. The setup of a
  plugin and the read of the sound server end with an error too, whatever goes wrong.
- GUI: a user service manager that hangs no longer freezes the window for good: a command of `systemctl` that takes
  more than 2 s is given up on, and the pill of the service says "unavailable".
- GUI: the window Log keeps the latest 5000 records, as its history does: its text grew for as long as the window was
  open.
- GUI: the bar of the virtual device and the chips of a list go off the screen at once when they are replaced, not a
  moment later; the menu of the bar closes with it.
- GUI: the dots of the states in the bar of Slots are drawn at the scale of the screen: they were drawn at twice the
  size and scaled, blurred at a scale of 1.5 or 3.
- GUI: the marks of "why" on the page Slots take the colors of a new theme at once, not with the next change of the
  slot.
- GUI: the menu of a right click (in a text, on a strip of the drawing) goes when it closes: each one stayed for as
  long as the window.
- GUI: the icons are drawn once per name and color. Every new page, window and theme drew all of them again and kept
  each copy, about 760 per window, for as long as the GUI ran.
- GUI: the bar over the drawing of the device no longer makes the window wider than the window manager gives it: its
  hint ends in … where it is short. Before, the right side of the window was cut off, and the drawing was off center
  with its right strips hidden.
- GUI: the entries of the list of channels wrap their lines with room between them; wrapped lines no longer run into
  the next entry.
- GUI: the lists of drop-down fields open inside the window, as popovers do: they no longer grab the keyboard and
  the mouse, so screenshot tools and the keys of the window manager work while one is open.
- GUI: the menus (the menu bar, Add, Add source, the binding of a part, the problems, the menu of a strip of the
  drawing and of a field) and the lists of suggestions under a field open inside the window too. A screenshot key
  works while one is open, and Alt no longer closes a menu. The keys stay as they were: Alt and the letter open a
  menu, the arrows move through it and its submenus, Enter picks, Esc closes.

- Simulate (the GUI and `xtouch-daemon simulate`) no longer fails on a channel of type `homeassistant`: it shows
  its label and `offline`, as while Home Assistant is not there.
- The daemon no longer hangs at its end while a client of the live view (the GUI) does not read: systemd killed it
  after 90 s. It drops such a client at once now.
- GUI: Start, Stop and Restart of the service no longer freeze the window until the daemon is done: they queue the
  job (`systemctl --no-block`) and the window shows the service changing. A frozen window could not be the virtual
  device the daemon drew its shutdown sequence on, nor read the live view.
- GUI: a daemon that starts shows in the window at once, so the drawing shows its startup sequence from the start. The
  window found it only at its next check, up to 3 s later.
- GUI: the drawing shows the shutdown sequence when the daemon stops. The daemon used to end its live view first, so
  the strips went dark at once.

- GUI: a change of the configuration file on disk while the window is open (an editor, a script, `init-config`) is
  no longer overwritten by the next save. Without unsaved changes the window reads the file again (one step to
  undo); with them a bar offers Reload or Keep mine. Saving a file that changed since it was read asks first.
- AUR (`xtouch-daemon-gui-bin` 0.2.0-2): `xtouch-daemon-gui-bin` needs `xtouch-daemon-bin` of its version or a newer one, no longer exactly its
  version, so an AUR helper can upgrade `xtouch-daemon-bin` first. An upgrade from 0.1.0 still needs one step by hand
  (see `RELEASING.md`).

### Security

- The daemon refuses to run as root, because the commands of the configuration would run as root. As root, only
  `schema`, `simulate`, `--help` and `--version` work. There is no option to allow it.
- The daemon refuses a configuration file that other users can change: one of another user (not root), or one that
  the group or others can write. The same applies to its directory, and to the target of a link and its directory,
  as with `StrictModes` of OpenSSH. The error names the file and the fix (`chmod go-w ...`). On a reload, the daemon
  logs the error and keeps the configuration it runs.
- A `[mqtt] password_file` or `[homeassistant] token_file` that other users can read is a warning in the log.

## [0.2.0] - 2026-11-19

### Added

- GUI: keys for the lists of Slots, Channels and States, in the menu Edit: Del (or Backspace) removes the candidate,
  channel, pool or state picked, Ctrl+C, Ctrl+X and Ctrl+V copy, cut and paste it as TOML (as in the file, so a text
  editor takes it, and TOML from the file can be pasted), Ctrl+D duplicates it, F2 goes to its id. In a field they
  edit its text. Ctrl+1 to Ctrl+4 show the pages. Help → Keyboard shortcuts lists the keys; the tooltips of the
  buttons name theirs.
- GUI: States has a button Duplicate.
- GUI: the control "Preview" next to Save and apply says where unsaved edits and Simulate show: "In the GUI" (the
  default), "On the device" (the device runs them before they are saved) or "Off" (the drawing mirrors the device).
  In the GUI they run on a virtual twin of the device in the daemon: a second set of strips with its own made-up sound
  server and voice chat, driven by the real engine, that touches nothing real. Its applications and people take the
  real names first and follow them; without Simulate it runs the real mode and states. Play, the cards and the
  why-panel follow the drawing. Simulate always includes the edits; opened while "Off", it shows in the GUI until it
  closes. A second window that takes the device moves the first one back to "In the GUI". Simulate and the preview
  in the GUI need a running daemon: without one the GUI says how to install and start it. Replaces "Try on the
  device".
- Pools of your own for applications and people: `[pool.<id>]` with `kind = "apps"` (`match`, `exclude`, `from`,
  `hold`, look) or `kind = "people"` (`people`, `from`, look). Each member gets a strip, a pool takes its members
  before `apps`, `people` and `auto`, and only while a slot names it. The GUI adds "Pool of applications" and "Pool of
  people" to the Add menu of Channels; Simulate and `check-config` know them.
- GUI: Channels has "Pool of channels" in its Add menu; the pools of channels of the file are listed under "Pools",
  with a form for their channels (ids and `#tags`) and side, and can be renamed and removed.
- Documentation: a "Concepts" page (channels, slots, states, pools, and the words that look alike, such as `apps`,
  `auto` and `device`); the start page and the README explain the model with an example and say what a pool is.
- Documentation: pages link the words of the project (slots, encoders, LEDs, Home Assistant, the GUI, ...) to where
  they are explained, at their first mention; a test checks that a page that uses a word three times links it.
- The GUI helps a first configuration: Channels has "Output from the sound server" and "Input from the sound
  server" in its Add menu, a hint while the file has no channel, and opens on the first channel; States has the
  starting points "In a call" and "Gaming" in its Add menu, and says what a state is while there is none; an empty
  slot says what it shows.
- `list-devices --snippet` prints a channel for every output and input, ready to paste (Bluetooth devices by a
  wildcard).
- `test --virtual-device` (and `[device] virtual = true`) runs the self-test on the virtual device; its error without a
  device says so.
- `check-config --all`: a table of more than 12 rows shows only the situations that differ in one thing by default.
- A Setup tour in the docs builds a whole configuration, step by step, in the GUI and in the file.
- Errors of a file name its line (`slots.7[0] (line 12): ...`), and say what is likely meant: the closest channel,
  option or state, and "two names in a row" for a condition like `in call`; a label that is missing says what it is
  for.
- Buttons of channels: `select`, `rec` and `solo` each take a table of what a press does, what a hold (longer than
  half a second) does and what the LED shows: `default`, `next` (shows the next device, the default stays),
  `profile`, `launch`, `talk` (push to talk), `mute_others` (a solo while held), `homeassistant` (events), the actions
  of `[controls]` (`cycle_modes`, `mode:<id>`, `toggle:<id>`, `{ launch = [...] }`) and `off`; the LED takes the
  indicators, `press` (what the press does) and `shown` (after `next`). `select = true`/`false` and `rec = "playing"`
  stay as short forms. A place in `[slots]` sets only what an LED shows. The GUI has a row per button with the
  three, showing the defaults of the type, and the preview of the Buttons card shows what a press and a hold lead to.

### Changed

- GUI: Duplicate on Channels copies pools of your own too, and a copy of `mic_2` is `mic_3` (was `mic_2_2`).
- GUI: "Used by" of a channel or state shows the slots as a row of small strips, lit where a slot shows it
  (outlined where only its controls use it); a click shows the slot. Pools and states that use it follow in words.
- GUI: the options of a form are set apart by a thin line. A place in Slots groups its options like the cards of a
  channel (Encoder, Display, Buttons, Fader and meter), has the meter as one choice, and its buttons show only what
  their LED shows (Select also `press = "off"`): what a button does belongs to the channel.
- GUI: in Play, a click on the drawing selects no strip, and the drawing looks like the device: no outline of the
  selection, the focus or the mouse, and strips nobody configured are not dimmed. The selection comes back with Select.
- GUI: the text of number fields starts where the text of the other fields does, and the chips of a list field have
  the same space to the edge of the field all around.
- GUI: the lists of Channels and States have round corners like the cards, and their selected line is a tint that
  keeps the colors of its text. The shadow at the edge of a scrolled list fades out at its ends. Scroll bars have
  round ends.
- The drawing of the GUI moves at the rate of the screen: meters fall and faders glide in the GUI itself, from what
  the daemon told once (the level and when it was set, where a fader goes and how fast), also in Simulate and the
  preview in the GUI. The daemon sends the live view when something changed instead of checking 20 times a second
  (10 for the twins), so nothing runs while nothing changes. A GUI needs a daemon of this version (the live view is
  version 2).
- GUI: the help of an option ends with what it takes when unset (a muted DEFAULT and the value as a chip) and
  Learn more ↗, set apart from the text on the same line.
- GUI: Device and Choices of an output or input channel are one list, Device. It writes `device` while its entries
  are devices alone, and `choices` once one has a label, a profile or a volume range.
- GUI, form of a channel: it starts with what its type is (e.g. what an output channel controls); a narrow window puts
  the name of an option above its field, and the drawing of a part above its options, so nothing is cut off.
  `choices` and `profiles` are a list of entries that open into their fields (volumes as numbers in %, the card and
  profile folded under "Switch the sound card first"), dragged into their order; the Display card shows the label of
  each. The meter is one choice (before the fader, after it, off) instead of a switch and an empty list. Remove is a
  trash can everywhere. The names of the options of a form line up in a column as wide as the longest one.
- GUI: fields for names (devices, cards, profiles, applications, people) open their list on a click and narrow it down
  while typing, by any part of a name or description or a pattern, with the matches highlighted; each line says what
  it is and where it is known from. The ▾ menus next to the fields are gone. Under a device, card or profile of a
  choice, a line says what the value matches. The devices of the profiles of a card that are not active are
  suggested too, and picking one for a choice fills in its card and profile.
- The daemon remembers the outputs and inputs it saw (`devices.json` in its state directory, for 90 days), and the GUI
  suggests them while they are not there, e.g. Bluetooth headphones that are off. Delete in the list forgets one.
- GUI: without a daemon the strips are dark and the pill says "No daemon", with how to start one. The drawing is
  only ever the device (the daemon's mirror), never a second rendering made in the GUI.
- GUI: the encoder of a place shows its default (`default: pick`) instead of staying blank, a pool of applications
  of your own offers no `pick`, and the columns of the choices table fit their titles.
- Documentation: the plugin internals and the haad controller sketch moved to Development; Troubleshooting has
  Voice chat and GUI; pages end with a "Next" pointer; the place options of a slot are a table.
- GUI: the list of Channels and the box Shows of a slot candidate have two groups, "Channels" (one strip each) and
  "Pools" (a member for each slot that names them: the built-in ones and your own); the Simulate bar says "apps"
  instead of "applications" so that it fits; the description of a pool no longer repeats the help of Shows; the
  lines of the Channels list show the names in the color of channels and the states and slots they name in theirs.
- A new file in the GUI starts empty instead of with the example's channels and slots 7 and 8.
- Renaming a channel or state in the GUI renames it in the slots, conditions, pools and controls that name it (they
  went red before).
- A file the GUI writes for the first time is written anew: sections in order, slots by number, no leftovers of the
  example's comments in the middle of your slots. The drawing keeps what the file showed while the file has problems.
- The page Device of Settings is called Extender, so "Device" is only the drawing of the device.
- A new line in a table of the GUI (choices, profiles) is not part of the file until you type in it, so it shows no
  "required" error before; `profiles` shows only on a channel that has it (`choices` does the same).
- After "Save and apply" without a running daemon the GUI points at the button that starts the service.
- GUI: a click on the pill of the service opens the service (Restart, Stop), its unit (the package's or your own,
  with its path and the program it starts, and Use the packaged unit) and the connections of the daemon. The header
  keeps only what the service needs: Install and start, Start, or Restart after an upgrade.
- Play: a drag on the knob of an encoder turns it (up or right is clockwise), holding the knob holds it down, and
  holding on an LED of the ring turns the encoder until the ring lights it.
- The development docs: the architecture is split by topic (audio, live view, GUI, testing), the design of channels,
  states and slots into a page per concept with only what holds now, and replaced designs (layouts, strips that move,
  how the slots were built) are under History.

### Fixed

- Play: the mouse wheel turned an encoder only to the left with a touchpad or a smooth wheel; parts of a notch now add
  up, the same both ways.
- A slot card too narrow for its candidates showed a scroll bar over its last candidate; the column of the cards
  scrolls instead.
- The built-in pools take what their places take: `[pool.apps]`, `[pool.auto]` and `[pool.devices]` refuse a
  `launch`, a `fader` and `encoder = "homeassistant"` (controls of a slot: `[controls]`), and `label` on them or on
  a place of `apps`, `auto` or `devices` says why instead of "Extra inputs are not permitted" on every slot. The GUI
  no longer offers those on a pool or a place.
- The node on the rail of a slot card sat a little above the text of the first candidate; it is in its middle now.
- The dot of a state (in the bar of Slots and the list of States) sat below the middle of its text: the font has
  no ○ and ●, and the fallback's sit low. The dot is drawn now.
- The Solo buttons of the mode chord held their slots, so a mode picked by the chord changed those two strips only
  after the release. They hold nothing, as designed.

## [0.1.0] - 2026-11-18

### Added

- A virtual X-Touch Extender, for the daemon without the device: `xtouch-daemon run --virtual-device` (or
  `[device] virtual = true`) drives it on a Unix socket instead of the real one, `xtouch-daemon virtual-device` runs
  it headless (`--broken-touch 1,4`), and the GUI opens it from the pill while the daemon waits for it: the mouse on
  the drawing is a hand on it (faders with and without a touch, buttons, encoders), a bar unplugs it, switches it off
  and on and breaks touch sensors. It speaks the bytes of the device, and does what the device does as far as
  [Hardware](docs/reference/hardware.md#the-virtual-device) knows. The live view shows the daemon's mirror of the device (the
  same model), so the GUI draws what reached the device, banners and flashes included, with the motors and meters
  moving as on it. See `docs/development/design/device-simulator.md`.
- Channels, states and slots (see the page Channels, states and slots and `docs/development/design/slots/index.md`):
  `[channel.*]` say what a strip can control, `[state.*]` what goes on (a call, a game, a mode), and `[slots]` what
  each of the 8 strips shows, as candidates with conditions (`"voip if call"`, `"mum if present"`). A slot gets
  another strip when what it shows changes, the others stay as they are (no blank texts), a slot that shows another
  candidate flashes its label and why (`gaming`, `not call`) for `switching.banner` seconds, `[controls]` claim the
  fader, encoder and buttons of a slot whatever it shows (a launch, a mode, a state toggled by hand, Home
  Assistant), and the chord (Solo of strips 1 and 8 held together) picks the next mode or does another action
  (`chord = { strips = [1, 8], action = "toggle:call" }`: `cycle_modes`, `mode:<id>`, `toggle:<state or mode>`). A
  file without `[slots]` shows `auto` on every slot; `[pool.apps] exclude` leaves out `speech-dispatcher` by
  default, `min_volume` and `max_volume` of channels and `apps` and `auto` slots are checked, and `launch` on a `person`
  channel is an error (`[controls]` does that). `check-config` prints the table of the slots, `init-config` writes
  an example, `xtouch-daemon mode` lists and picks the modes, `xtouch-daemon why <slot or channel>` tells why a slot
  shows what it does, `xtouch-daemon simulate` what the slots show in given states, `xtouch-daemon observe` records
  what plays and runs, and `simulate --replay` replays such a recording through a configuration. With `[mqtt]`, Home
  Assistant gets `select.<ns>_mode`, a binary sensor per state (`since`, `source`, `override`), an override select
  per state, an input switch per state with `homeassistant = true`, `binary_sensor.<ns>_<channel>_shown` and
  `sensor.<ns>_slot_<n>` (what the slot shows, with `label`, `kind`, `via` and `reason`). The live view tells the
  mode, the states and what each slot shows and why, and takes requests to pick a mode and to override a state; the
  GUI shows the mode in a pill next to the preview, with the states and slots in its tooltip.
  The GUI edits this format: a rail with the pages Slots (the states, to override or pick, and a card per slot
  with its candidates, their conditions as chips and ▶ on the one shown, to add, remove, drag or move with
  Ctrl+Up/Down; the inspector edits what a candidate shows, when and the options of its place, says where else its
  channel is used, and lists the controls of the slot; above it the why line: why the slot shows what it does,
  which `xtouch-daemon why <slot or channel>` tells too; Simulate shows with a frame around the device what the
  slots would show in another mode, with other states on or channels absent, without sending anything (Esc ends it)), Channels (the channels, `[pool.apps]`,
  `[pool.people]` and `[pool.auto]`, with Add, Duplicate and Remove, and where each is used), States (modes first, their sources,
  delays and where they are used, what the daemon says about each, an override or a mode picked) and Settings. Problems lead to their channel, state or setting.
- Presets: named groups of well-known applications for the lists that match applications by name, e.g.
  `match = ["@browsers"]` or `processes = ["@steam-games"]`, next to names of one's own. `@browsers`, `@voip`,
  `@steam-games`, `@games`, `@music` and `@video` work in `match` of `apps` channels, `apps` and `processes` of states
  and `exclude` of `[pool.apps]`, each with the names of the streams or of the processes of its applications (e.g. Steam's
  `reaper` for `@steam-games` in `processes`). An unknown preset, or one in a list it is not for, is an error that says
  what fits. `check-config` shows what each one stands for, `list-apps` the presets of each application that plays
  (`Brave (@browsers)`), and the GUI suggests the presets that fit a list, with what they stand for as the tooltip.
  See the new page Presets.
- `choices` on `output` and `input` strips: one strip for several devices used one at a time, each maybe in a
  profile of its sound card (`card`, `profile`), with a label and a volume range of its own. Select goes to the next
  one that is there: it switches the card's profile first if needed, then makes the device the default; the label
  shows at once, a failed switch goes back, quick presses step through. The strip follows a default changed
  elsewhere. With `[mqtt]`, `select.<ns>_<id>_output` (`_input`) chooses in Home Assistant. `check-config`
  describes it ("output: Phones, Speaker or Buds (Select switches)").
- GUI: `choices` with the devices, cards and profiles to pick from per line.
- `list-devices` shows the description of each sound card next to its name.
- `launch` on `apps` and `auto` channels: Select starts the command (a list, or one string split like a shell
  would, never through a shell) while the strip's application does not run, e.g. Mumble with a `mumble://` URL that
  joins a channel. "Runs" counts processes too (a silent Mumble), the Select LED flashes while it starts and is on
  while it runs. It starts as a transient systemd user service, so a restart of the daemon does not end it.
  `launch_when_running` starts it always (`apps`, `auto`). `check-config` shows it, the GUI edits it.
- The people of a voice chat on the strips: one per strip, the name on the LCD, lit in `talking_color` while they
  talk, the fader for their volume and Mute to mute them. They sit on the slots that show `people`, and share
  those of `auto` with the applications (`[pool.people] from` and `order`). A `person` channel (a name, or several names of one person, ignoring case) keeps a
  person on a strip, shown dark with `away` while they are not there (`label` names it). The daemon keeps the
  volume and mute set for each name and sets them again when the person comes back. `[voip]` picks where they come from: `bridge`, a
  plugin of the voice chat client on the socket `$XDG_RUNTIME_DIR/xtouch-daemon-voip.sock` (the protocol is in the
  documentation, versioned), or `demo` people who talk in turns.
- A `[voip]` section is optional: without one the people come from its defaults (the `bridge` provider).
- A Mumble plugin (`integrations/mumble`, Mumble 1.4 and later) for the strips of people: the people of your channel, who
  talks and how loud, the fader for their volume (the plugin's own, on top of Mumble's local volume) and Mute for
  Mumble's local mute (shown in Mumble; a local mute set in Mumble lights the button). "Install Mumble plugin" on the GUI's page "Voice chat" (or `xtouch-daemon mumble-plugin --install`)
  hands it to Mumble's installer, building it first in a checkout; the page lists the steps and tells whether Mumble
  is connected. Releases ship the plugin in `/usr/share/xtouch-daemon/`, CI builds it.
- The live view tells the names of the voice chat's participants and who is on which strip.
- `just screenshot` renders the screenshots of the README and the documentation (docs/images/) offscreen, with a
  demo configuration and device, so they can be updated with the GUI.
- "Live preview" in the GUI: while it is on, the device runs the configuration in the editor before it is saved
  and follows every change. Saving keeps it; turning it off, closing the window, or a window that crashed or hangs
  brings back the file, and so does a change of the file on disk or a reload. Errors of the daemon show inline. It needs a daemon of this version (restart an older
  one), which takes previews only from its own user. It sits next to Save and apply as "Try on the device", only
  while there are unsaved changes, with a pill that says what the device runs (the saved file, the changes, or what
  is wrong).

- `lit_when_idle` on audio strips: the LCD keeps its backlight while the strip has nothing to control, e.g. an
  `apps` group whose applications don't play.
- The GUI explains every option without the documentation: the help names the default, a choice says what the
  chosen value does (e.g. `recording` for the Rec LED, each value also as a tooltip in the list), a strip type what
  it controls, and "Learn more" links open the matching section of the documentation.
- `behavior.max_volume` is 130 by default: 100 % sits at the 0 dB mark of the faders (77 % of the travel), and
  the top 23 % amplify up to 130 %, with one slope over the whole travel. `max_volume = 100` puts 100 % at the top
  again.
- Arch Linux packages in the AUR: `xtouch-daemon-bin` (the daemon with its own Python 3.14, the systemd user unit
  `/usr/lib/systemd/user/xtouch-daemon.service` and the example configuration) and `xtouch-daemon-gui-bin` (the GUI
  on the system's PyQt6, `xtouch-daemon-gui`, with a menu entry), built from the release tarballs on GitHub.
- `install-service` of the package takes the unit of the package instead of writing one;
  `install-service --remove-override` removes a unit in `~/.config/systemd/user` that overrides it.
- The GUI shows which unit runs the service ("packaged", or the program of a unit in `~/.config/systemd/user`),
  removes one that overrides the package's ("Use the packaged unit"), and highlights Restart when the daemon runs
  another version than the one installed, e.g. after an upgrade.
- The live view tells the version of the daemon.
- The GUI's window Device shows the device on every page: docked above the page at first, at any side, or as a
  window of its own (e.g. on another screen), kept for the next start; View → Device closes and opens it. The
  strips keep pictures of themselves, so they draw about ten times faster while it changes size, also while the
  live view moves their meters and faders; they are drawn sharp once the size stays.
- Handles between the two panes of the pages Slots, Channels and States: the form of what is picked has most of the
  width at first, and each page keeps its share.
- Previews of the controls in the GUI: the options of a channel are in cards by the part of the strip (encoder,
  display, buttons, fader and meter), each with a drawing of that part that shows what the options do on the
  device in a few steps (‹ and ›), each with a caption, e.g. which LEDs light while an application records, or whether the meter stays up while
  the fader goes down (`meter_point`).
- Colors for states (violet), channels (teal) and slots (orange) in the whole GUI, in both themes: the icons of
  their pages, the chips on the cards of the slots, the state bar, and the words and sections in the help.
- Shorter help for the options, written for someone at the device: what changes there first, short sentences,
  details behind "Learn more". The rules are in `AGENTS.md` (Writing help).
- The condition of a candidate (When, on the page Slots) is a code field: states violet, channels in `present(...)`
  teal, keywords bold, a mistake (an unknown state, a condition that ends too early) underlined in red with what is
  wrong in its tooltip, and the words that fit offered while typing (Ctrl+Space: all of them). The candidate the
  device shows has a green dot instead of ▶, which read as "opens"; the options of its place show with their
  values (`color = white`) instead of their names alone. Shows and When have help, with "Learn more" to the
  slots and to the new section [Conditions](docs/configuration/slots.md#conditions), which documents the grammar of
  conditions.
- The form of a state asks in order: State or Mode (label and priority only for a mode), then On while: Sources
  (only those it has, Add source for more, ✕ to remove one) or Condition (the field of the page Slots, without
  `present`), never both. Delays and overrides are folded away until a state has one. A state whose last option
  is removed stays (it was removed with it).
- On the cards of the page Slots, `present` is spelled out in what it means for the channel or pool (`when browser plays
  → browser`, `mic is connected`, `mum is in the voice chat`) in a color of its own (olive), apart from the teal of what
  the slot shows, and chips of one condition are joined by "or". Conditions are outlined chips, what the slot shows
  filled ones. A rail joins the candidates of a card ("else" between two, numbered, a green node on the one shown);
  above it they are dimmed with why they did not win, below it as not reached. A pool without a condition reads `when
  app without a slot → apps` (an outlined chip), and a tiny LCD after each candidate has the color its strip gets (its
  own, the channel's or the pool's). A slot whose pools have no member left ends its rail in "nothing to show: the strip
  is dark" instead of marking the last pool as shown; `xtouch-daemon why` says `shows nothing: people has none left` and
  `simulate` `- (dark: people has none left)`. The chip of the pool shown names its member (`apps · firefox`), its
  tooltip who waits; cards grow and shrink smoothly.
- Three built-in pools: `apps` (the applications that play and have no slot), `people` (the people of the voice
  chat) and `auto` (both, sharing its slots, people first). A slot says where people sit:
  `5 = ["people", "apps"]` is a person, else the next application; a pool with no member for a slot hands it to the
  pool or `-` right below it, and a slot two pools could fill goes to the one higher in its stack. `from` sets the
  side each fills from (`[pool.people]` from the right, `[pool.apps]` from the left by default). `[people]` is
  `[pool.people]` now, `hold` and `exclude` moved from `[pool.auto]` to `[pool.apps]`, `in_auto` is `in_pool`;
  `check-config` names the old spellings. `present(apps)` and `present(people)` work in conditions,
  `present(auto)` holds while either does. `check-config` notes candidates that never show and people that can
  sit nowhere, `xtouch-daemon why people` tells who sits where and who waits, and the GUI's Simulate takes a
  number of people in the call and of applications that play. See `docs/development/design/slots/people.md`.
- Select and Play above the drawing of the device in the GUI. Select: dragging a strip moves its slot (candidates and
  controls) to another place, the others glide aside, as do Ctrl+Left/Right and the context menu. Play: the mouse is a
  hand on the device, on the virtual device the GUI hosts or on the device of a running daemon, which takes a new
  live-view request `play` as if the device sent the event. "Try without a device" starts a daemon with the virtual
  device and opens it in the window while no daemon runs.
- Simulate on the device: with "Try on the device" on, the GUI's Simulate runs on the device too (real or virtual),
  with its delays and dwells, real applications, people and devices as stand-ins first and made-up ones for the rest,
  and Play works on it. The switch is there while Simulate is open, the pill says "On the device · simulated", and
  Home Assistant never sees the situation. `StartPreview` takes a `situation` and no `config` (the file's), snapshots
  tell `simulated`. See `docs/development/history/try-and-simulate.md`.
- The GUI's pages are a window Configuration, like the window Device: each docks at any side or floats as a window of
  its own (e.g. on another screen). Its rail shows icons only, » shows their names.
- The GUI's pills moved to what they are about: "Live" and the mode ("Mode: gaming", "No mode") to the bar of the
  window Device, Home Assistant into the pill of the service, which tells the worst problem of the daemon's
  connections (device, sound server, Home Assistant, voice chat); a click on it lists them with their settings.
- The GUI's title names the file (• with unsaved changes) instead of a line in the header.
- Help in the GUI without waiting for tooltips: the footer shows the first sentence of the tooltip under the mouse at
  once (tooltips follow after 300 ms), pills with ▾ open their details on a click (the pill next to Save with the
  path of the file, Live, the mode with the states and buttons to pick one), and Play and "Try on the device" say
  next to them why they are off. A popover has a row per thing with a bar in the color of how it does (a problem
  also tinted, its fix as the main button), states in their color, `code` and paths in a monospace font.
  Popovers are drawn inside the window: they no longer grab the keyboard and the mouse, so screenshot tools and the
  keys of the window manager keep working while one is open.
  Tooltips have a slimmer frame and the colors of the help: states, channels and slots in their colors, `code` in a
  monospace font, what follows the first paragraph muted.
- The states above the cards of the slots open a popover instead of a menu: what turned the state on, its override
  (marked as real: the device and Home Assistant follow it) and "Simulate it off/on" from the situation there is.
- What the GUI read from the sound server is a pill: a click lists the outputs, inputs and applications, or why it
  couldn't, with "Read again" (the popover stays open and shows what it read).
- Popovers are titled with what they are about ("Connections", "Mode and states", "Sound server") and don't repeat
  the pill that opened them.
- Simulate, the states and the sound server share one row above the slots; Simulate comes first and stays where it
  is while the what-ifs replace the states.
- "Learn more" opens the documentation of the installed version; addresses without a version (older links) and of
  versions not published yet go to the same page of the latest documentation instead of "not found".
- The inspector of a slot says it plainly: a pool with no member on a slot is "no application on a slot" (or
  nobody, no device, no person or application), members without `app:`, the controls line what `[controls]` claims
  of the slot or that it claims none, and the help of a pool that the candidate below gets the slot it can't fill.
  `xtouch-daemon why` words pools the same way.
- The inspector of a slot starts with the path of its candidates (`Slot 3 › 1 games › 2 apps`, the one it shows
  with a dot, a click picks one) instead of "Slot 3 · candidate 2", then a box of what goes on: why it shows what it
  shows a step a line, what the candidate shows and where it is now, and `[controls]`. The form comes after it.
- Depth: lists and pages that scroll cast a soft shadow at an edge where more is hidden, popovers a shadow on the
  window. The help colors people and applications (and `apps`, `devices`, `present`) too, and the controls of the
  device (Select, the fader, ...) stand out.
- Dragging the handle between the panes of a page no longer lags: where it was left is written once, when it is let
  go, not on every move.
- The documentation colors the words of the configuration as the GUI's help does: states and modes, channels (and
  pools, people, applications), slots, `present`, their sections in `code` (`[state.gaming]`, `apps`), and the
  controls of the device stand out. Code blocks, links and headings stay as they are.
- Play with a daemon that waits for the virtual device (`[device] virtual = true`) opens it in the window and plays
  on it, instead of being off with "device not connected".
- A changed `[device] name` or `virtual` no longer needs a restart: a reload lets go of the device and connects to
  the other one. While the daemon runs without a device, "Use the virtual device" above the drawing in the GUI
  switches it to the virtual device and opens it.
- Switching a state between sources and a condition asks in plain words, lists the sources or the condition it
  removes, and has "Remove and switch" and Cancel instead of Yes and No.
- The picked candidate of a slot card is an even, rounded tint, without the frame of its list around it.
- The documentation has sections: Getting started (install, first steps, without a device), Guides, Configuration
  (the channel types and the parts of a strip grouped), Reference (commands, hardware and protocol, the voice chat
  bridge) and Development (architecture and all design documents). Pages moved, so their addresses changed.
- An icon: four strips of the device (encoders, LCDs, faders), in the README, the documentation and the GUI's header
  and window, and of the desktop file of `xtouch-daemon-gui-bin`.
- The documentation has a version per release (and `dev` for main) with a version selector, built once per version
  with mike to the branch `gh-pages`; `just docs-at <ref>` serves the documentation of any commit locally.
- A built-in pool `devices`: the outputs and inputs no channel has (a USB headset, Bluetooth speakers), on the slots
  that name `devices`, each as the `output` or `input` strip of that device. A channel without `device` has the
  default device of its direction. `[pool.devices]` takes `from` (left by default), `exclude` (node names or
  descriptions), `hold` (5 s a device keeps its slot after it went away) and the look of an output strip; `auto`
  doesn't take devices. `present(devices)` works in conditions, and the GUI's Simulate takes a number of devices.
- A menu bar in the GUI: File (Save and apply, Revert, Quit), Edit (Undo, Redo), View (the window Device, the theme,
  the zoom) and Help (the documentation).
- "Stop" in the header of the GUI while the service runs: stops it, but leaves it enabled.
- The strips of the GUI look like the device: the ring has 13 LEDs, the LCD is a negative display (the backlight
  shines around a dark panel and through its characters and the line between its two lines), the meter has 8 LEDs next to the buttons (REC, SOLO and MUTE square, SELECT wider), whose names are printed under them,
  and the faders are longer, with the dB scale of the device: the middle of the cap marks the value, -∞ at the
  bottom, 0 dB at 77 % of the travel and +10 dB at the top.
  The meter lights its LEDs for a level as the device does (7 for the loudest audio, the red CLIP LED when it clips).
- GUI zoom, 67..300 %: Ctrl++ / Ctrl+= larger, Ctrl+- smaller, Ctrl+0 100 %, and View → Zoom. It scales
  the whole window, the strips too, and is kept for the next start.
- `number.<ns>_<id>_meter` on `homeassistant` strips: Home Assistant sets the LED meter, 0..100 %, and the daemon
  holds the level.
- The GUI shows the connection to Home Assistant: a pill next to the preview while the daemon uses `[mqtt]`
  (connected, or what is wrong: not authorized, refused, unknown host, unreachable), the same with details on the
  page "Home Assistant", and "Test connection", which tries the settings in the editor before they are saved.
- 100 % at the 0 dB mark of the faders (about 77 % of the travel, `behavior.unity_at`) on strips that go above
  100 %: the travel above the mark covers the amplification. The faders of such strips were linear.
- `[device] startup` and `shutdown`: how the strips light up after a connect and go dark at the end: `instant`,
  `sweep` (one after the other, the default), `curtain` (from the middle outwards, and back) or `show` (a wave of
  light: white backlights, buttons, meters and filling rings).
- The encoder shows the exact value of what it did on the LCD for 2 s: the balance (`L 15%`, `center`), the
  position in the track (`1:05`), `playing`/`paused`, which application of how many (`2/5`), `pinned`/`auto`, the
  number in Home Assistant.
- `[device] touchless_faders`: faders whose touch sensor failed work without it: a move counts as a touch, half a
  second without a move as letting go.
- `[device] touch_required = false`: every move of a fader counts, as on `touchless_faders`, e.g. a fingertip
  pushing a fader from below, which the touch sensor does not notice.
- Strip types `output` and `input` (a device, several with Select switching between them, e.g. any Bluetooth
  headphones with `bluez_output.*`, or the default one; Select makes it the default), `apps` (all streams of
  a group of applications), `auto` (the next application that plays) and `empty`.
- `profiles` on `output` and `input` strips: Rec switches the sound card between profiles, e.g. analog and digital
  output; the label of the active profile names the strip (e.g. "Phones" and "Speaker"), and the new device
  becomes the default if the old one was. `list-devices` lists the profiles of the cards.
- `min_volume` and `max_volume` on strips and profiles: the range of the fader, up to 200 % (also
  `behavior.max_volume`, which was limited to 150 %).
- `encoder` on strips: what the encoder does; `balance` (left/right, a push centers it) is the default for devices,
  `volume` the fine steps of the volume.
- `encoder = "pick"`, the default for `auto` strips: the encoder picks the application, a push pins it.
- `encoder = "media"`, the default for `apps` strips: the media player of the applications (MPRIS over D-Bus):
  turning seeks 5 s per step, a push plays or pauses, the ring fills up with how far the track is (blinking while
  paused, dark while stopped). A paused player keeps the strip active after its streams are gone, until it is
  stopped or closed.
- `encoder = "homeassistant"` and `fader = "homeassistant"` on audio strips: one control is a number entity in Home
  Assistant (e.g. a light), the other one sets the volume. `id` names the entities.
- Motor faders that glide smoothly (also after a connect, from the bottom), follow changes made elsewhere, stay still
  while touched, and get their value again after arriving so the motor doesn't stop short. Strips with nothing to
  control (an application that ended, a device that is gone, the daemon stopping) put their faders away slowly.
- Startup and shutdown sequences: the strips light up one after the other from the left after a connect, and go dark
  from the right when the daemon stops.
- LCD labels, volume and state on a backlight in the strip's color; Mute LED; encoder for fine steps, push to reset.
- Passive LED meters from `pw-record` captures.
- Strip type `homeassistant`: the fader, encoder, LCD lines and color, LEDs and button events of a strip become
  Home Assistant entities over MQTT discovery (`[mqtt]` section), for automations.
- Rec and Solo LEDs as configurable indicators (`rec`, `solo`): recording, playing, default, muted. By default Rec is
  lit while an application records the device, or while the applications of the strip record.
- Reconnects to the device and the sound server.
- systemd user service with `Type=notify`, reload on SIGHUP, journal log levels, and a dark surface on shutdown.
- Commands `run`, `check-config`, `init-config`, `list-devices`, `list-apps`, `test` and `install-service`.
- `xtouch-daemon gui` (extra `gui`): edits the configuration in a window with a preview of the eight strips (click to
  edit, drag to move), suggestions from the sound server, the errors next to the options, and the comments of the file
  kept on saving. It reloads the running daemon after saving (the service, or one started from a terminal or an IDE),
  and shows, installs, starts and restarts the service.
- `xtouch-daemon run` notes its process and configuration file in `$XDG_RUNTIME_DIR/xtouch-daemon.json` while it runs,
  and a second one does not start.
- The GUI shows the strips live, as the device shows them (LCDs, LEDs, rings, faders, meters), from the running
  daemon, which serves them on `$XDG_RUNTIME_DIR/xtouch-daemon.sock`, and says whether the device runs the saved file.
  Global settings have a tab of their own, apart from the options of the selected strip. A dragged strip leaves its
  place and the others make room (Escape cancels); strips also move with Ctrl+arrows and their context menu, to any of
  the 8 places. Removing a strip leaves an `auto` strip in its place, so the others stay where they are. Every edit
  can be undone (Ctrl+Z), also removing a strip and reverting the file.
- A clip indicator: when the audio of a strip peaks at full scale, its meter lights all 8 LEDs, the red one at the
  top too, for half a second. Below that, the meter uses 7 LEDs. The `homeassistant` meter entity reaches the red LED
  at 100 %.
- `meter_point`: whether the meters show the level before the volume and Mute of a strip (`"pre_fader"`, the
  default, like the channel meters of a hardware mixer) or after them (`"post_fader"`). Set in `[behavior]`, per
  channel and per place in a slot; the place wins over the channel, the channel over `[behavior]`. The monitor of an output is before its volume (so its pre-fader meter is what it was
  before, and post-fader multiplies by the volume); streams and inputs apply their volume and Mute in their own
  PipeWire node, so their pre-fader level is the captured one divided by the volume, and a muted stream or input
  stays dark either way. On the strips of people the Mumble plugin tells the level before and after the participant's
  volume; a muted participant who talks lights the meter before the fader (Mumble doesn't fetch their voice). The
  GUI shows it next to `meter` and on the behavior page; `check-config` names post-fader meters.
- A documentation site (Zensical, published to GitHub Pages): getting started, a page per topic of the
  configuration, Home Assistant, the GUI, every command, troubleshooting, hardware and architecture.

### Fixed

- The GUI said the pools `apps` and `people` were not used by a slot while slots showed `auto`, which shares them;
  and the help of a list of streams named `exclude` of `[pool.auto]`, which is on `[pool.apps]`.
- The GUI window jumped around when it opened and the first time a candidate of a slot was picked: the help of
  every option showed as a window of its own for a moment, and the desktop made room for each. The window also
  opens at a size the screen has room for, and the drawing of the device gets smaller (down to about a third), so
  the window fits on smaller screens and at a larger zoom.
- The GUI window grew wider while it was open: longer texts in the header and the footer (the path with
  "unsaved changes", the status, the sound server) and more state buttons on the page Slots made it need more
  width. Those texts now end in … where they don't fit (the whole text is the tooltip), and the state bar scrolls
  sideways. Picking a candidate of a slot no longer builds its options again, and the cards of the slots and the
  list of the channels are only built again when they change.
- The list of a choice in the GUI was too short for two values and hid one: it now opens under the field, with
  room for every value.
- "Save and apply" in the GUI stayed off for a file changed outside the GUI, so the daemon could not be told to
  take it: it is now on while the daemon runs another version of the file, and then only reloads it.
- The mouse wheel over a number, a choice or a slider in the GUI changed its value while scrolling the page; it now
  scrolls the page.
- Selecting a strip in the GUI built its whole page again, so the options jumped around several times per click,
  and the live view laid out the window about 40 times a second. The pages are now built once and only take the
  new values; the options of a strip are in the order of the device, from the encoder down to the fader.
- A fader dragged to a new value jumped back to where it was before when it was let go, while the volume stayed at
  the new value (the device moves a released fader to the value it got last).
- The ring of `encoder = "balance"` flickered while the fader moved: it went dark after every change of the
  volume until the sound server reported it.
- The meters came up to 64 ms late, by a different amount per strip (pw-record buffered its output): two
  meters of the same audio now move together.
- After the device was switched off and on again, the faders stayed at the bottom: they come up to their values
  again.
- The meter of an output that was the default followed the default to the next output after Select (WirePlumber
  makes such a capture follow the default); meters now stay with their device.
- A balance a hair off the center lit only the center LED of the ring, like an exact center.
- Volumes above 153 % (`max_volume` up to 200) ended at 153 %: pulsectl limits volumes to where the sliders of
  pavucontrol end.

[Unreleased]: https://github.com/markusressel/xtouch-daemon/compare/0.9.0...HEAD
[0.9.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.9.0
[0.8.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.8.0
[0.7.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.7.0
[0.6.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.6.0
[0.5.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.5.0
[0.4.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.4.0
[0.3.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.3.0
[0.2.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.2.0
[0.1.0]: https://github.com/markusressel/xtouch-daemon/releases/tag/0.1.0
