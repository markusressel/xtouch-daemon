# Design: a software mixer

Status: built on the branch `feat/mixer-prototype` as a standalone application, to try out; the rest of this page
is the proposal it started from. The user decided on shape B below (a window of its own, not a page of the editor), and
on the daemon's features in the first version. See [Mixer](../../guides/mixer.md) for what it does.

## As built

```mermaid
graph LR
    QML[XTouch.Mixer QML] --> Mixer[mixer/backend.py Mixer]
    Mixer --> Domain[gui/domain/mixer*.py]
    Mixer --> Audio[mixer/audio.py MixerAudio thread]
    Mixer --> Link[mixer/link.py DaemonLink]
    Audio --> Pulse[PulseBackend, xtouch-mixer]
    Audio --> Levels[LevelBank: a Meter per strip in view]
    Link --> Live[LiveView: Snapshot, Act]
```

| Module | What |
|---|---|
| `cli/mixer.py` | `xtouch-daemon mixer` and the console script `xtouch-mixer` (`pyproject.toml`); without the extra `gui` it says how to install it. |
| `gui/quick/mixer/app.py` | `run_mixer()`: a `QApplication`, `make_engine()` (the theme and style of the GUI) and `XTouch.Mixer/MixerWindow.qml`. Nothing of the editor: no document, no forms, no pages. |
| `gui/quick/mixer/backend.py` | `Mixer`, the root object of the QML: the rows (`KeyedListModel`, key per row, the sound cards among them), the folded sections, the held applications (`StreamHolds`, with a timer to its next deadline), the levels, the open details, the scales of the volume bars (`customScale` for a custom channel), and the slots for every change. |
| `gui/quick/volume.py`, `gui/domain/volume.py` | `BarScale` for QML (`volume_scale()`, `balance_scale()`) over the pure `Range`: a drag relative to its start, the detent at the notch, steps to the next multiple, `balance_text`. |
| `gui/quick/mixer/audio.py` | `MixerAudio`: its own `PulseBackend` in a thread with an asyncio loop; the writes through `Coalescer`, the meters through `LevelBank`. |
| `gui/quick/mixer/link.py` | `DaemonLink`: the `LiveView` of the daemon (retried every 3 s), its snapshot as a `DaemonView`, `Act` requests and their refusals. |
| `gui/quick/mixer/settings.py` | What it remembers (`xtouch-mixer.conf`): folded sections, compact, on top, meters, volumes above 100 %, the unlocked channels (by `app:<name>` and `device:<node>`), the size of each layout. |
| `audio/pins.py` | `Pins`: which streams and recordings are pinned to a target, from PipeWire's `default` metadata (`pw-metadata -m`), and writing them; `PinningBackend`, the `PulseBackend` of the mixer, whose moves pin and whose states fill `Stream.pinned`. In `audio/` so the daemon can use it later. |
| `gui/domain/mixer.py` | Pure: `mixer_strips(audio, daemon, collapsed, expanded, held, folded, homes)` joins the sound server with the daemon (a stream's channel by `ChannelView.streams`, an output's by `devices`, the strip of the control surface by the slots), the heading of each section (its count, and the summary of a folded one), `card_rows` (the last section), `custom_text` (a custom channel's value at a place of its bar, in its `format`), `decibel_text` and `volume_text` (percent and dB of the cubic volume); `_finish` adds what a row shows that follows from the rest (the dropdown, the tips, `expanded`). |
| `gui/domain/mixer_writes.py` | `Change` → `write_of()` (the sound server) or `act_of()` (a channel: `choose`, `volume`, `mute`, `loudness`, `loudness_profile`); `Coalescer`. |
| `gui/domain/mixer_holds.py` | `StreamHolds`: the applications whose streams went that keep their row (`Lingering` and `app_matches` of `slots/inputs.py`), what was set on them meanwhile (`Apply`), `hold_timer` (the share and badge of a held row). |
| `gui/domain/mixer_levels.py` | `level_targets()` per strip (post-fader: a stream's own node, an output's monitor scaled by its gain), `LevelBank` (a `Meter` of `audio/meter.py` per strip in view, falling one LED per reading). |
| `qml/XTouch/Mixer/` | `MixerWindow`, `MixerToolbar` (the footer), `MixerList` (a vertical `ListView`: it builds only the rows in view, which are the ones metered), `MixerRow` with `LevelMeter`, `RouteBox`, `StripTag` and `RowDetails`; `SectionDivider` with `SectionHeading` (a button: it folds the section), `CardRow` (a row of the section Sound cards). The volume bar is `XTouch.Controls/VolumeBar`. |
| `daemon/actions.py` | The `Act` actions `volume`, `mute`, `loudness`, `loudness_profile`, and `ChannelView` with kind, label, color, volume, Mute, devices, streams and even loudness (see [Actions from outside](actions.md)). |

Decisions taken while building it:

- **The meters are the mixer's own captures**, not a `WatchLevels` of the daemon: the same passive `pw-record` as the
  strips of the device, only for the strips in view, 0.3 s after they change (a delay that a change doesn't start again:
  the daemon tells its state many times a second). With the daemon, a strip the device shows is captured twice. The
  levels go to QML 20 times a second while any LED is lit, then stop. The captures say `application.name =
  "xtouch-mixer"` (`mixer_levels.APPLICATION`), so pactl and pwvucontrol tell them from the daemon's; passive, they
  are no rows of the mixer, as the daemon's meters and pavucontrol's "Peak detect" aren't.
- **The toolbar is a footer**: the rows come first, at the top. It is calm: the color of the window with a line over
  it, the status and icon buttons for the view; its popovers open upwards. A section folds by a click on its heading
  (a chevron, Space or Enter with the focus), not by check boxes in the footer: the heading stays with its count and a
  line of what it holds (the names of its rows, or "Default: …" of outputs and inputs), so nothing vanishes unseen.
- **No picture of the control surface**: its own LCDs show what its strips show; the tag of a row (the number of the
  strip, in the color of its LCD) is the link. A section of tiles over the rows took room and said it twice.
- **The volume in percent and dB** beside the meter, the dB in caption size (`decibel_text`, 60 dB per decade, −∞ at
  0 %), in a column of a fixed width (`mixerPercentWidth`) for `150 %` / `+10.6 dB`; compact rows leave the dB to the
  tooltip, as two lines don't fit 34 px.
- **Plain strips write to the sound server, channels through the daemon.** A stream that a channel takes still has its
  own strip in Playback that sets its own volume; the channel's strip in Channels sets the channel's.
- **Notification sounds are no strips** (`Stream.event`: `media.role` event or notification, or an `event.id`).
- **Unplugged ports are no choice**, unless in use; ports that can't tell stay.
- **A dense list** (after three prototypes: a dense list, cards, and a list with inline details): a row of 48 px per
  stream, device or channel, like pavucontrol and pwvucontrol, and not the look of the device (its LCDs, knobs and
  keys were too big for a desktop window). A click on the name or the arrow opens the details inline (`Reveal`): dB,
  balance, port, card profile, even loudness. Under `mixerNarrow` (640 px) a row takes two lines and the dropdown goes
  into the details; the content keeps `mixerContentMaximum` in the middle of a wide window.
- **Our own volume bar** (`VolumeBar`), not Qt's slider: a slim track filled in the color of the row, a slim cap (a
  fader cap from the side), small ticks every 25 % and a line across the track at 100 % (`Size.VOLUME_UNITY`), the
  fill above 100 % brighter (`Wash.FILL_ABOVE`). The bars of a group share one scale (`scale_groups`: a channel with
  its rows, else a section), from 0 to the furthest `maxVolume` in it (`Range.start`/`end`, `shown`), so 100 % lines
  up; a bar takes only its own `minVolume`..`maxVolume` and is thin beyond (`Size.VOLUME_TRACK_OUTSIDE`). Not one
  scale for the window: one choice up to 200 % would halve every bar. A bar keeps its scale during a drag and glides
  to a new one after (`Theme.resize`). A drag moves relative
  to where it started, so a click doesn't jump (an accidental click doesn't blast the sound); near 100 % it snaps (2 %),
  Shift is five times finer without the snap. The wheel over the bar steps 5 % (Shift 1 %), as in GNOME's mixers;
  elsewhere it scrolls. Keys: arrows, Page Up/Down, Home 0 %, End 100 % (not 150 %). A change from outside follows in
  `Theme.follow` (`Motion.FOLLOW`, 70 ms, OutCubic): a fader of the control surface sends about 10 updates a second,
  100 ms apart, so each glide ends before the next value comes and the bar never trails behind (`Theme.fade`, 150 ms,
  did). A drag never animates, and the LEDs of the meter step without a fade. The balance uses the same bar from -100 to 100 with its notch in the middle. The
  numbers are pure functions (`gui/domain/volume.py`).
- **A calm fill**: the fill is the hue of the row at `Theme.wash.fill` (65 %) over the grey track, a muted bar at
  `Theme.wash.fillMuted` (30 %), a disabled one grey; the color bar at the left keeps the full hue and the cap is bright.
  Of four variants (toned down, translucent with a bright top edge, LED segments, a gradient to the cap) the plain
  toned-down fill stayed: on a 4 px track it is the only one that stays sharp at every zoom.
- **The tree, while the daemon has channels** (after five mockups: a tree, lanes of a graph, dots, chips, and focus on
  hover; the user picked the tree with the focus): `mixer_strips` puts the rows a channel holds under it (`tree`:
  `parent`, `child`, `last`), playback, recording, output, input in that order, and the rest into Playback, Recording
  and the "Other ..." sections, with a grey bar (the accent looked like the blue of a channel) unless a strip shows the row:
  with the default configuration every application is on an `auto` strip, so neither "other" nor grey fits it.
  Recording isn't "other" either: a recording is under a channel only with the playback of its application, so mostly
  there is none it could be "other" than. Without rows, Recording and the "Other ..." sections don't show: they take no
  drops and only say that nothing is missing. Playback stays when it is
  empty, or the list would jump with each start and stop, and without channels every section stays ("No output" is a
  problem to see). The daemon tells a channel's playback streams (`ChannelView.streams`) and devices (`devices`), not
  its recordings: a recording goes with the playback of its application. A device of two channels stands under the first
  only (`DaemonView.device_channel`: the channel that controls it now first).
- **A channel that is its one device is one row** (`_merged`): `out` over the default output said the volume, meter
  and strip twice, four rows for the two channels of the default configuration. The row is that of the device (its
  key, so Default, port, boost and drops work, and changes go to the sound server) with the name, color and range of
  the channel. A channel with choices, applications or even loudness stays a tree.
- **No strip numbers without a control surface** (`DaemonView.connected`): the daemon tells what the strips would show
  also while none is connected. Nothing is "other" or grey then either: who has no strips mixes with the sections, and
  the channels are the extra.
- **A row per choice** (the user's decision): under a channel with choices, one full row per choice, whatever it is
  underneath (a device, a profile of a card; a wildcard choice is one choice per device it found, one without a match
  isn't there), keyed by the choice (`x:<channel>:<choice>`) so it stays in place when the channel switches: the row
  of a choice changes from "Not active" to "Active" where it is, instead of leaving and coming back. Its changes go to
  its device (`device`, the backend's `_target`). A choice whose device is there shows that device live, chosen or
  not (something may play there directly). One a profile switch away shows the volume its device had last
  (`KnownDevice.volume`, which the daemon keeps when the device goes and every hour while it stays, instead of the
  mixer reading WirePlumber's own state files); a change waits in the mixer (`_wanted`) and is set once when the
  device comes, as for a held application. The mixer does it, not the daemon: the daemon doesn't keep wanted
  volumes, and WirePlumber restores the sink's own volume when it comes, before the mixer sees it, so the one change
  after it doesn't fight either. One not connected has its bar off. The Default check of a choice that isn't active
  sends `choose` (the switch that keeps a browser playing), not a click on the row: the bar must stay draggable. Outside channels (Other outputs, without a daemon) a
  row is an output, its ports and the profile of its card stay in its details: no rows per port. Two choices with a `port` of one device
  are two rows: the volume belongs to the port that plays, so the other row has none until it is switched to.
- **What the live view adds for it**: `ChannelView.name` (the channel's `label` in the configuration, else its id:
  `label` names the choice), `choice_devices` (the node name of each choice's device, empty while it isn't there,
  from `ChoiceStrip.choice_devices`) and `choice_patterns` (each choice's `device` in the configuration, to find it
  among the devices the daemon remembers). New fields with defaults: an older daemon or mixer reads the other's
  snapshots; the volumes of `KnownDevices` go in a list of their own for the same reason. A held
  application stays under the channel it had (`stream_homes`). Without channels the sections stand flat, not as
  "Other ..." everywhere. A channel folds its rows (its chevron, remembered per channel id).
- **Rows move, they don't jump**: `KeyedListModel.show` moves a row that changes its place (`beginMoveRows`, the
  fewest: those out of the longest run in order), so when Main switches its output the output glides to its new
  place (the `move` transition of the list). `SlideTransition` (every list's `displaced` and `move`) also brings
  opacity and scale to 1: Qt leaves an `add` transition where it was when a move cuts it short, and a row that came
  back (a profile switch removes and adds a sink) and moved at once stayed faded out, an empty gap.
- **How a row looks** (`look`): `active` (something plays, the chosen choice) with its name bright and the fill at
  `Theme.wash.fill`; `inactive` (nothing plays, a choice not chosen) with a grey name and the fill at
  `wash.fillInactive` (22 %), its color bar at `disabledOpacity`, all of it working; `unavailable` (a choice not
  connected) with a faint name and color bar (`faintOpacity`) and the bar off (the track alone). Muted keeps its red
  icon and `wash.fillMuted`, a held row its badge.
- **Updates settle** for `SETTLE_MS` (30 ms) before the rows change: a switch of a channel comes as several changes
  of the sound server and the daemon within a few ms, which moved the rows twice.
- **Focus on hover**: only on the color bar of a row (wider under the mouse) or its strip tag, not on the whole row,
  which was distracting. Each row names the rows related to it (`links`, pure: its channel with the channel's rows, the
  output it plays to and the streams that play to it). After the mouse rests `Theme.focusDelay` (150 ms) on a row, the
  rows not related to it fade to `Theme.focusDim` (38 %) and the related ones are tinted in their color; it ends the
  same delay after the mouse leaves, so crossing the rows doesn't flicker. No dimming while a name or a volume is
  dragged, nor for a row without relations.
- **Applications that went stay a while**, as the daemon holds them (`StreamHolds` reuses `Lingering` and
  `app_matches` of `slots/inputs.py`, and the MPRIS players of `audio/media.py`): a browser ends the stream of a
  paused video a few seconds after the pause. A row stays at least as long as the daemon keeps the application, and may
  stay longer: while the daemon lists it in `SlotsState.kept` (a paused player: the badge says "Paused" and stays
  full; the `hold` of its pool: its time counts to the daemon's end), then `ENDED_HOLD` (10 s). The daemon tells, so
  the mixer needs none of its configuration; without a daemon that tells, a paused MPRIS player keeps the row.
  A held row is dim and has a badge beside its name ("Ended · 8 s", `HoldBadge`), whose fill in the row's color
  drains until the row goes; its tooltip says the rest. A badge, not the subtitle: a compact row has no subtitle, and
  a line along the bottom edge of the row read as a separator. Its volume and Mute still work: the mixer keeps them per application and sets them
  on its next stream, once. WirePlumber restores the volume an application had on its new stream itself; the mixer sets
  only what changed while the row was held, so the two never fight. A change on a held row starts its time again.
  Tests don't reach the session bus: `MixerDeps.players` is None there, so no player is paused.
- **The meter beside the bar, upright**, never on its track: the level and the volume are different scales (a meter
  can be high at 50 %, and the red clip LED should never light by intent at 100 %). Unlit LEDs keep a trace of their
  color; the loudest stays lit for `Theme.meterHold` (1 s). The levels are mono, so one column.
- **Compact stays**: low rows (34 px) on one line, no subtitles, no decibels, its own window size: a small mixer
  in a corner, on top.
- **The meter is the device's**: the 8 LEDs of `looks.METER_TONES` (4 green, 3 orange, the red clip LED on top), lit
  by `looks.meter_leds` from the levels 0..14 of `audio.meter`, as the device lights them.
- **The zoom is the GUI's** (`settings.load_zoom`, one value in `xtouch-daemon-gui.conf`): a new zoom closes the window
  and `run_mixer` starts the next one, as `run_quick` does.
- **An older daemon** (without the feature `mix`) tells only the choices of its channels: the mixer shows its channels
  with choices and those on a strip, with the lower line of the LCD of that strip, a disabled volume bar with a
  tooltip of why, and refuses `volume`, `mute` and `loudness` before sending them.
- **"Default" in the dropdown of a stream** (and of a recording): the stream follows the default output, or is
  pinned to one. The pin is PipeWire's: the keys `target.object` (the `object.serial` of the target) and `target.node`
  (its node id), type `Spa:Id`, in the `default` metadata, with the stream's node id (`object.id`) as subject; -1 or no
  key follows the default. `pactl move-sink-input` pins too, but a move to the current default output unpins (sets
  -1): before, picking the current default silently unpinned, and nothing could pin to it. So the mixer writes the
  metadata itself with `pw-metadata` (WirePlumber moves the stream when its keys change, as pwvucontrol does it) and
  reads it with a long-running `pw-metadata -m -n default`. Picking an output, or dropping a stream on it, pins,
  also to the current default; "Default" unpins (both keys -1). A pinned stream shows a pin before the name of its
  output. Everywhere but the streams in a loudness filter, which keep "Even loudness" without a list. Without
  `pw-metadata` (or while it doesn't run) the pins are unknown (`pinned` None): no "Default", a move is a plain move.
  The recording of an output's monitor has no "Default": what an output plays is no input.
- **The format** in the details (`format_text`: "Stereo · 48 kHz · 32-bit float", the tooltip `2ch 48000Hz F32LE`), from
  pulsectl's `sample_spec`. pulsectl keeps that field as the ctypes struct of libpulse, which points into memory
  libpulse frees after its callback: `audio/pulse.py` copies it while the struct is there (`_keep_sample_spec`, set as
  `_init_from_struct` of the four info classes). Not on channel rows (several streams); a choice row shows its device's.
- **Volumes per channel**: the line Channels in the details has a lock. Locked (at first): the balance, as before.
  Unlocked: a bar per channel named by its position ("Front left", `position_name`), with its percent; the volume bar
  of the row still moves them together and keeps their ratios (`scaled_volume`). The lock is remembered per
  application and per device (`lockKey`), not per row, so a new stream of Firefox comes unlocked. Not on channel rows
  (several streams) nor held ones; a choice row acts on its device. `channel_volumes` caps a channel at the end of the
  row's bar.
- **Volume above 100 %** is a switch, on at first (open question 9): on, the bars of streams and devices end at 150 %;
  off, at 100 %, and a volume above that stretches its bar to the next tick over it (`volume_maximum`), so it doesn't
  jump down and the bar doesn't change with every percent. A channel's bar ends where its fader does
  (`ChannelView.max_volume`, its `max_volume` else `behavior.max_volume`; 150 from an older daemon), whatever the
  switch says: the daemon caps it there anyway. Each end has its `BarScale` (`Mixer.scaleFor`).
- **Settings and keys in one popover** (a `Popover` from the button before the gear, F1): the switch and the list of
  keys. One table, `backend.KEYS`, gives both the `Shortcut`s of the window (`shortcuts`, through an `Instantiator`)
  and the list (`keyGroups`), so they can't drift.
- **A warning of QML only logs** in the real window (`load_mixer_window(strict=False)`), and fails the tests: a
  desktop's key bound twice once kept the window from starting.

Later: a row of "Other playback" dropped onto a channel adds the application to that channel. That edits the
configuration: the application's name goes into the channel's `match` (the editor already saves the file the way it
keeps comments), and the daemon reloads its configuration by itself, so the stream moves under the channel. The drop
would need a confirmation of what changes in the file.

Not built yet: the 300 ms delay for short streams, the default output through a choice (`output:<node>` targets), pins
to a slot, known devices that are off, the volume of the monitor of an output, the style of the meters, a beep on a
change of the volume.

The GUI should become the everyday mixer of the machine, like pavucontrol or pwvucontrol: on a laptop without a
control surface, and on the desktop next to the X-Touch Extender. This page compares what such a mixer needs with
what the project has, proposes where the mixer lives and how it reaches the sound server, sketches the page, and
estimates the work per phase.

It builds on [Actions from outside](actions.md): what only the daemon can do (a choice, a loudness filter, a pin to a
slot) goes through its `Act` request. This page adds target kinds to that request, it changes nothing of it.

## Why not just pavucontrol

pavucontrol works next to the daemon today: the daemon follows every change of the sound server. But it shows the
sound server, not the daemon:

- A default output chosen in pavucontrol is a default the daemon "follows": the choice of `main_output` is not
  remembered for `switch_on_connect`, and Home Assistant learns it late (see [Actions from outside](actions.md#why-through-the-daemon)).
- A profile switch in pavucontrol pauses the media of browsers. The daemon switches through its null output
  (`PulseBackend.set_card_profile()`, `_hold_default()`), so they keep playing.
- pavucontrol lists the streams of the loudness filters (`xtouch-loudness-*`) as if they were applications, and lets
  you move a stream out of a filter, which the daemon then moves back.
- It knows nothing of channels, choices, slots, states and modes: which channel takes Firefox, what slot 3 shows, why.

The mixer shows all of that, and works without a daemon, too.

## 1. Gap analysis

"Model" is `audio/model.py` (`AudioState`) and `audio/backend.py` (`AudioBackend`), "daemon" the daemon and its
socket, "GUI" the window. "Has" means it exists and works today.

| Feature of pavucontrol / pwvucontrol | Model | Daemon | GUI | Work |
|---|---|---|---|---|
| Playback streams: list, application name | has (`Stream`, `app`, `binary`, `pid`) | uses them for `apps`/`auto` | names only (suggestions in forms) | list rows: S |
| Stream: media name ("YouTube – …"), icon | missing (`media.name`, `application.icon_name` are in the proplist) | – | – | two fields: S |
| Stream: volume, mute | has (`set_stream_volume`, `set_stream_mute`) | through a strip | the virtual device only | slider and button: S |
| Stream: balance | has (`balance`, `set_stream_balance`) | encoder `balance` | – | S |
| Stream: volume per channel (unlocked) | has (`channels`, `positions`, `set_*_channels`) | – | the details, unlocked | built |
| Stream: move to output | has (`sink`, `move_stream`) | `apps` with `device` | – | combo box: S |
| Recording streams: list | has (`Capture`: app, device, corked) | presence (`records_matching`) | – | S |
| Recording stream: volume, mute, move to input | missing (no volume, mute, setters) | – | – | fields and three setters: S |
| Outputs/inputs: volume, mute, balance | has | `output`/`input` channels | – | S |
| Outputs/inputs: set default | has (`set_default`) | `Select`, choices | – | through `Act` when a choice covers it: M |
| Outputs/inputs: ports (headphones jack, line out) | missing (`port_list`, `port_active`, `available`) | – | – | model, setter, combo: S |
| Cards: profiles | has (`Card.profiles`, `set_card_profile` with the null-output hold) | `profile` button, choices | – | combo: S |
| Cards: profile available or not, Bluetooth codecs | missing (`available` of a profile; codecs are profiles under pipewire-pulse) | – | – | S |
| Peak meters per row | `audio/meter.py` (`pw-record`, passive, per stream serial or node) | for bound strips only (`Desk`) | LEDs of the virtual device | new watch of levels: M |
| Monitor sources | filtered out (`_is_monitor`) | the monitor is captured for meters | – | only as capture targets: S (rows not planned) |
| Virtual devices, filters, links (pwvucontrol, Helvum) | not in the pulse API | loudness filters (`audio/loudness.py`) | – | native PipeWire: L, not planned |
| Applications that went away (pavucontrol forgets them) | – | the daemon remembers devices (`devices.json`) | known devices in forms | – |

What the daemon has and pavucontrol hasn't, which the mixer shows:

| Daemon feature | Where | In the mixer |
|---|---|---|
| Channels: which application belongs to which channel | `config/`, `SlotMixer.channels` | a colored chip on a row ("browser") |
| Choices: switch an output by a label, remembered, without pausing browsers | `ChoiceStrip` | the output column of a channel; default via `Act` |
| Even loudness per channel, its profile | `audio/loudness.py`, `loudness`, `loudness_profile` | a switch and a profile choice per channel; the filter's own stream is no row |
| Slots: what each strip shows, and why | `SlotsState`, `HoldView` | "slot 3" badge; "not shown" with why |
| Pin to a slot, pick an application of `auto` | `SlotEngine.pin()`, `pick()` | "Show on slot …" in the row's menu (`slot N pick`) |
| Modes and states | `Rig.request_mode()`, `request_override()` | the header of the page, as in the page Slots |
| Devices it saw (Bluetooth that is off) | `daemon/device_memory.py` | greyed rows in Outputs, "last seen …" |

## 2. Architecture

### Where the mixer lives

| | Shape | For | Against |
|---|---|---|---|
| A | A page "Mixer" in the window, first in the rail | one window, shares the live view, the theme, the footer; no new process | the window is a configuration editor: it loads the document, the forms, the schema |
| B | A separate small app (`xtouch-daemon mixer`, its own QML root) | starts fast, small | a second window type, second set of tests, duplicated plumbing |
| C | A tray icon with a mixer in a popup | always one click away | a popup window is forbidden (AGENTS.md: it grabs the display); `QSystemTrayIcon` needs QtWidgets |

**Recommendation: A, with a compact start.** The mixer is a page of the window. `xtouch-daemon gui --page mixer`
(alias `xtouch-daemon mixer`) opens the window on it, small, without building the other pages: they are
`KeptLoader`s and cost nothing until shown ([Writing QML](../qt-quick.md#build-only-what-shows)). The document is still
read, but not built into forms. The window remembers its geometry per start page, so the laptop's mixer window stays
small while the editor stays big. A tray icon is out (open question 3).

### Reading: the GUI follows the sound server itself

The GUI already follows pipewire-pulse in a thread (`window/audio_loader.py`, `AudioLoader.follow()`,
`deps.follow_audio` with `audio/pulse.py` `follow_state()`), for the footer's pill and the suggestions of the forms. The
mixer reads the same `AudioState`. It does not get the audio state from the daemon:

| Option | For | Against |
|---|---|---|
| The daemon puts its `AudioState` into `Snapshot` | one source | the snapshot goes out on every strip change; a stream list makes every line 2-5 KB bigger; no mixer without a daemon |
| A separate line `Audio`, sent to clients that ask | small snapshots | still no mixer without a daemon; a second copy of what pulse tells anyway |
| **The GUI follows pulse itself** (chosen) | works with and without a daemon; nothing new on the socket; exists | two pulse clients (as with pavucontrol today) |

The daemon adds only what pulse can't tell, all of which the snapshot has or [Actions from outside](actions.md) adds:
`slots` (what each slot shows), `channels` (`ChannelView`: choice, volume, shown where; actions.md phase 1),
`sounding`, `KnownDevices`. The mixer joins the two by node name and stream index in `gui/domain/mixer.py`.

### Writing: who changes what

"The daemon is the single writer" means: what the daemon manages, only it changes. The sound server stays the truth
for plain levels, as today with pavucontrol (the daemon keeps no volumes, see [Architecture](../architecture/index.md#decisions),
"No volume restore").

| Change | Daemon runs, has `act` | No daemon (or an old one) |
|---|---|---|
| Volume, mute, balance of a stream, an output, an input, a recording | the GUI's own pulse connection | the same |
| Move a stream or a recording | the GUI's pulse connection; refused for a stream in a loudness filter ("Even loudness of browser routes it") | direct |
| Port of an output or input | direct | direct |
| Default output/input | `Act("output:<node>", "default")`: the daemon makes the choice of the channel that has that output, else `set_default` | direct `set_default` |
| Card profile | `Act("card:<name>", "profile", {"profile": ...})`: the daemon's backend, null-output hold, choices updated | the GUI's own `PulseBackend.set_card_profile()`: the same hold, no choices |
| Choice, loudness, loudness profile, volume of a channel | `Act("channel:<id>", ...)` (actions.md) | not shown: no daemon, no channels |
| Pin to a slot, pick | `Act("slot:<n>", "pick", ...)` (actions.md phase 2) | not shown |

Direct writes use a `PulseBackend` of the GUI, run in an asyncio loop in the thread of the `AudioLoader`. So the
mixer and the daemon share one implementation of every command, including the profile switch that keeps browsers
playing. A slider writes like a fader: only the latest value, once the previous command finished
("Coalesced volume commands" in [Architecture](../architecture/index.md#decisions)).

A level change by the GUI moves the motor fader of the strip that shows it, as a change in pavucontrol does today. A
fader in the hand stays where it is (`Strip`: the motor holds still while touched).

### Levels: a watch over the socket

The meters of the daemon capture only what the strips show (`Desk`, `Meter`). The mixer needs a level for every row in
view.

```mermaid
graph LR
    GUI -- "WatchLevels(targets in view)" --> Live[LiveServer]
    Live --> Levels[daemon/levels.py<br/>LevelWatch]
    Levels -- "one capture per target, shared with Desk" --> PwRecord[pw-record, passive]
    PwRecord -- "peaks, 50 a second" --> Levels
    Levels -- "Levels line, 10 a second" --> GUI
```

- **Its own line, only to clients that ask**, like the log (`WatchLog`, `LogLines`): a snapshot never carries levels.
  `WatchLevels` names the targets of the rows in view; a new one replaces it; an empty one or a hidden window ends it.
- **Peaks, and the fall drawn by the GUI.** A `Levels` line has the peak of each target since the last line and when
  (`time.monotonic()`, as `meter_at`). The GUI draws the fall at the rate of the screen. 10 lines a second, like
  `METER_INTERVAL`: 20 targets cost about 600 bytes a line, 6 KB/s per client. The socket is not the cost.
- **The captures are the cost.** One `pw-record` per target. A capture the `Desk` runs already is shared, by
  `CaptureTarget` (both use `audio/meter.py`). Rows that scroll out of view stop their capture after a grace period
  (2 s), so scrolling doesn't start and end processes.
- **Without a daemon** the GUI runs the same `Meter` captures in its asyncio thread. With a daemon it never captures
  itself: the daemon owns the processes (`conftest.no_leaks` and the shutdown order know them there).
- **Passive, as the strips.** A level shows only while something plays, and never keeps an output awake or lights the
  microphone indicator. pavucontrol's peak streams do both; this is better and stays.

### The twin and previews

The mixer acts on reality only. While a preview of the GUI runs on the device, `Act` on a channel goes to the
previewed rig, as actions.md decides (its open question 9). The mixer's own direct writes don't care.

## 3. UX sketch

### The page

Five tabs, as pavucontrol, plus Channels in front when a daemon runs. A segmented control (`SegmentGroup`), not a
`TabBar`: our controls only.

```text
┌ Mixer ───────────────────────────────────────────────────────────── mode: gaming ▾ ┐
│ [Channels] [Playback] [Recording] [Outputs] [Inputs] [Cards]       ○ Show all      │
├────────────────────────────────────────────────────────────────────────────────────┤
│ ◉ Firefox · YouTube – lofi beats            browser  slot 3   Phones ▾   🔇        │
│   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━○──────────────  72 %    L ─────●───── R        │
│   ▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯                             │
│ ◉ Spotify · Daft Punk – Veridis Quo         music    not shown ⓘ  Speaker ▾ 🔇     │
│   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━○───  95 %                       │
│   ▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▮▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯▯                             │
│ ◉ Discord                                   people   slot 5   via even loudness 🔇 │
│   ━━━━━━━━━━━━━━━━━━━━━━━━━━○───────────────────────  55 %                         │
└────────────────────────────────────────────────────────────────────────────────────┘
```

- The chip (`browser`) is the channel that takes the stream, in the channel's color; none for a stream no channel
  takes. "slot 3" says which strip shows it; "not shown ⓘ" opens a `Popover` with the why of the slot
  (`HoldView`, as the page Slots has it). Without a daemon both are absent.
- "Phones ▾" is the output: a `ComboBox` (its list an item, `popupType: Popup.Item`). "via even loudness" replaces it
  for a stream in a filter, with a tip that names the channel.
- "Show all" also lists the streams of the daemon's meters and loudness filters, and monitors. Off by default.

The tab Channels is the daemon's mixer: all channels, not only the 8 on the strips.

```text
│ Channels                                                                           │
│ ■ main_output  [Phones] [Speaker] [Buds –]   ━━━━━━━━━━○──── 64 %  🔇   slot 1     │
│ ■ browser      Even loudness [on]  Night ▾   ━━━━━━━━━━━━━○─ 80 %  🔇   slot 3     │
│ ■ music                                      ━━━━━━━━━━━━━━○ 95 %  🔇   ⋯ Show on… │
│ ■ mic          [Rode] [Headset]              ━━━━━━━━○────── 50 %  🔇   slot 8     │
```

The choices are a `Segmented` row: one click is `Act("channel:main_output", "choose", {"choice": "Speaker"})`; an
unavailable choice is greyed ("Buds –"), with "Buds is not there" as tip. "Show on…" lists the slots that can show
the channel (`slot N pick`).

Outputs and Inputs add the default, the port and the card's profile in one row:

```text
│ ★ Phones (Family 17h HD Audio)   Port: Headphones ▾   Profile: Analog Stereo ▾  🔇 │
│   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━○─────────  64 %   L ─────●───── R             │
│ ☆ Buds (WH-1000XM4)              not there · seen 2 days ago                      │
```

★ is the default; a click on ☆ makes it the default (through `Act` when a daemon runs). Cards repeats the profiles
of all cards, also of cards without a device in the current profile (S/PDIF while analog is active).

### Compact

Below `Theme.compactWidth` (about 480 px) a row is one line: name, slider, mute; the output, the balance and the chips
go into a `Popover` behind a row's `⋯`. The tabs become a `ComboBox`. The meter is a 3 px line under the slider. This
is the laptop's mixer window (`xtouch-daemon mixer`, 420×560 by default).

```text
┌ Mixer ─────────────── Playback ▾ ┐
│ Firefox   ━━━━━━━━━━○──── 72 🔇 ⋯│
│ Spotify   ━━━━━━━━━━━━━○─ 95 🔇 ⋯│
│ Discord   ━━━━━━○──────── 55 🔇 ⋯│
└──────────────────────────────────┘
```

The width decides the layout in QML (a layout fact); what a row shows stays the backend's.

## 4. Implementation draft

### Model and backend (`audio/`)

```python
# audio/model.py
@dataclass(frozen=True)
class Port:
    name: str  # "analog-output-headphones"
    description: str  # "Headphones"
    available: bool | None  # None: the card can't tell (PA_PORT_AVAILABLE_UNKNOWN)


@dataclass(frozen=True)
class Device:
    ...  # unchanged fields
    ports: tuple[Port, ...] = ()
    port: str | None = None  # the active port
    channels: tuple[float, ...] = ()  # the fraction of each channel, in the order of `channel_names`
    channel_names: tuple[str, ...] = ()  # "front-left", ...


@dataclass(frozen=True)
class Stream:
    ...
    media: str = ""  # media.name: "YouTube – lofi beats"
    icon: str | None = None  # application.icon_name
    channels: tuple[float, ...] = ()
    channel_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class Capture:
    ...
    volume: int = 100
    muted: bool = False
    fraction: float | None = None
    media: str = ""


@dataclass(frozen=True)
class Profile:
    ...
    available: bool = True
```

New fields have defaults, so the fakes and every `AudioState(...)` in the tests stay valid. `AudioBackend` grows:

```python
async def set_device_port(self, direction: Direction, name: str, port: str) -> None: ...
async def set_capture_volume(self, index: int, percent: int) -> None: ...
async def set_capture_mute(self, index: int, muted: bool) -> None: ...
async def move_capture(self, index: int, source: str) -> None: ...
async def set_channel_volumes(self, target: VolumeTarget, fractions: tuple[float, ...]) -> None: ...  # phase 5
```

Every fake `AudioBackend` in `tests/support/` gets the methods (recording them, as for the existing ones).

### The live protocol (`live/messages.py`)

```python
@dataclass(frozen=True)
class LevelTarget:
    node: str | None  # a node name, or a stream serial; None for the default output (as CaptureTarget)
    monitor: bool  # an output: its monitor

    @property
    def key(self) -> str: ...  # "o:alsa_output.pci…", "s:412": the key in Levels.peaks


@dataclass(frozen=True)
class WatchLevels:
    """Send the levels of these targets, 10 times a second, until another WatchLevels, an empty one, or the end."""

    targets: tuple[LevelTarget, ...]


@dataclass(frozen=True)
class Levels:
    at: float  # time.monotonic() of the peaks
    peaks: dict[str, float]  # LevelTarget.key -> amplitude since the last line, post-fader, 1.0 full scale


type LevelRequest = WatchLevels  # handled by the LiveServer with the daemon's LevelWatch, like LogRequest
```

`FEATURES += ("levels",)`. `VERSION` stays 2 (new line type; an older GUI skips lines it can't decode).

### The action targets (`Act`, from actions.md)

actions.md addresses `channel:`, `slot:`, `mode`, `state:`. The mixer adds three kinds to the same registry, with the
same `Reply` codes:

| Target | Action | Runs |
|---|---|---|
| `output:<node>`, `input:<node>` | `default` | the `ChoiceStrip.choose()` of the first channel whose choices contain the device, else `backend.set_default()` |
| `card:<name>` | `profile` `{"profile": name}` | the `ChoiceStrip` whose choice is that profile, else `backend.set_card_profile()` |
| `channel:<id>` | `choose`, `volume`, `mute`, `loudness`, `loudness-profile` | as actions.md, phases 1 and 2 |
| `slot:<n>` | `pick` | as actions.md, phase 2 |

The first two matter for the "follows a default it did not set" problem: a mixer click is an explicit choice, so
`_back` is forgotten and Home Assistant hears it at once. The CLI gets them for free (`xtouch-daemon output
alsa_output.… default`), but they need no CLI group in this work.

### Daemon (`daemon/`)

| File | What |
|---|---|
| `daemon/levels.py` (new) | `LevelWatch`: the targets per client, their union, one capture per target via the `Capturer` of `audio/meter.py`; shares captures with the `Desk` by `CaptureTarget`; emits `Levels` through the `LiveServer` every `METER_INTERVAL`. |
| `daemon/desk.py` | expose its running captures for sharing (`captures() -> Mapping[CaptureTarget, ...]`), or move the pool of captures out of `Meter` into a `CapturePool` both use. |
| `live/server.py` | route `WatchLevels` to the `LevelWatch`, end a client's watch when it goes. |
| registry (actions.md) | the entries `output.default`, `input.default`, `card.profile`. |

```python
class LevelWatch:
    def __init__(self, pool: CapturePool, send: Callable[[ClientId, Levels], None], clock: Callable[[], float]): ...
    def watch(self, client: ClientId, targets: frozenset[LevelTarget]) -> None: ...  # replaces; empty ends
    def drop(self, client: ClientId) -> None: ...
    async def run(self) -> None: ...  # every METER_INTERVAL: take the peaks, send one Levels per client
```

### GUI (`gui/`)

| File | What |
|---|---|
| `gui/domain/mixer.py` (new) | Pure: `mixer_rows(audio, channels, slots, tab, show_all) -> tuple[MixerRow, ...]`, joining pulse and the daemon; what a row shows, its chips, whether its output can move, which writer a change takes. Most tests are here. |
| `gui/domain/mixer_writes.py` (new) | `MixerWrite` (a closed set of changes) and `route(write, daemon_features) -> Act | Direct`. |
| `gui/quick/pages/mixer.py` (new) | `MixerPage(QObject)`: a `KeyedListModel` per tab (key: `s:<index>`, `o:<node>`, `c:<channel>`), slots for QML, the coalescing of slider writes, `WatchLevels` for the rows in view. |
| `gui/quick/window/audio_loader.py` | runs an asyncio loop in its thread; owns the GUI's `PulseBackend` for direct writes (`submit(coroutine)`). |
| `gui/quick/window/levels.py` (new) | `LevelFeed`: from the daemon's `Levels` lines, or from local `Meter` captures without a daemon. Exposes `levelOf(key) -> (peak, at)`. |
| `gui/quick/window/shell.py` | `RAIL` gets `("mixer", "Mixer")` first; the start page and compact geometry. |
| `cli/editor.py` | `gui --page mixer`, and `mixer` as its alias. |
| `qml/XTouch/Pages/MixerPage.qml`, `MixerRow.qml`, `MixerChannelRow.qml`, `MixerDeviceRow.qml` (new) | the page and its delegates. |
| `qml/XTouch/Controls/VolumeSlider.qml`, `LevelBar.qml` (new) | the slider (percent, a mark at 100 %, up to `behavior.max_volume`) and the meter drawn at the rate of the screen. |

```python
@dataclass(frozen=True)
class MixerRow:
    key: str                         # "s:412", "o:alsa_output.…", "c:browser"
    title: str                       # "Firefox"
    detail: str                      # "YouTube – lofi beats"
    icon: str                        # an icon name, a fallback by kind
    volume: int
    muted: bool
    balance: float | None
    channel: str | None              # the chip: the channel that takes it
    slot: int | None                 # shown on this slot (from 1); None: not shown
    why: str                         # why not shown, for the popover; "" when shown
    target: str | None               # the output or input it plays to or records
    targets: tuple[tuple[str, str], ...]   # what it can move to: (node, description)
    movable: bool                    # False in a loudness filter
    movable_tip: str
    default: bool
    level: str | None                # LevelTarget.key; None: no meter

class MixerWrite:   # one of
    SetVolume(key: str, percent: int); SetMute(key: str, muted: bool); SetBalance(key: str, balance: float)
    Move(key: str, to: str); MakeDefault(key: str); SetProfile(card: str, profile: str); SetPort(key: str, port: str)
    Choose(channel: str, choice: str); Loudness(channel: str, on: bool)
```

```qml
// MixerRow.qml: shows and moves; the backend decides
Item {
    id: row
    required property string key
    required property var row            // MixerRow, complete: no `?? ""`
    objectName: "mixerRow-" + key
    implicitHeight: compact ? Theme.rowHeight : column.implicitHeight

    ColumnLayout {
        id: column
        RowLayout {
            Icon { name: row.row.icon }
            FadeText { text: row.row.title; font: Theme.titleFont }
            FadeText { text: row.row.detail; color: Theme.dimText; elide: Text.ElideRight; Layout.fillWidth: true }
            Chip { visible: row.row.channel !== null; text: row.row.channel; color: Theme.channelColor }
            Pill { text: row.row.slot ? "slot " + row.row.slot : "not shown"; onClicked: whyPopover.open() }
            ComboBox { visible: row.row.movable; model: row.row.targets; onActivated: page.move(row.key, index) }
            IconButton { icon: row.row.muted ? "muted" : "volume"; onClicked: page.toggleMute(row.key) }
        }
        VolumeSlider {
            value: row.row.volume
            onMoved: page.setVolume(row.key, value)       // coalesced in Python
            Behavior on value { NumberAnimation { duration: Theme.fade } }
        }
        LevelBar { key: row.row.level ?? ""; feed: levels; visible: row.row.level !== null }
    }
    Popover { id: whyPopover; title: "Slot"; /* the why, as on the page Slots */ }
}
```

The rows come and go as `Reveal`s through `KeyedListModel` with a stable key, so a new stream slides in and one that
ends fades out ([motion](motion.md)). The page is a `KeptLoader` with a `Skeleton`.

## 5. Plan

Estimates are in days at the pace of this repository (about 900 commits and 52,000 lines of Python in 20 days of
work, with agents): code, lean tests, docs and screenshots included. A careful hand alone takes three to five times
as long. S is up to a day, M two to four, L a week or more.

| Phase | Delivers | Size | Days |
|---|---|---|---|
| 1. Plain mixer, direct | The page Mixer with Playback, Recording, Outputs, Inputs, Cards: volume, mute, balance, move, default, port, profile (with the null-output hold, so browsers keep playing). The GUI's own pulse connection, with or without a daemon. Model fields: ports, `media`, `icon`, capture volume and mute, profile `available`. `xtouch-daemon mixer` with the compact layout. No meters, no channels. | M | 4-5 |
| 2. Levels | `WatchLevels`/`Levels`, `daemon/levels.py` with captures shared with the `Desk`; local captures without a daemon; `LevelBar`. Measure the cost of 20 captures first (risk 1). | M | 2-3 |
| 3. The daemon in the mixer | Chips (channel), slot badges and the why, the tab Channels: choices, loudness and its profile, volume, Show on slot. Default and profile through `Act` (`output:`, `input:`, `card:` targets). Filter streams hidden, not movable. Known devices as greyed rows. | M | 3-4 |
| 4. Polish | Per-channel volume (unlocked), the volume above 100 % up to `behavior.max_volume`, icons by `application.icon_name`, keyboard (arrows step 5 %, M mutes), a filter field, docs guide "Use it as your mixer", screenshots. | S-M | 2-3 |
| 5. Native PipeWire (optional) | Links, virtual devices, filter chains, as pwvucontrol and Helvum: a native PipeWire client (`pw-dump` / `pw-cli` or a C helper). | L | 7-10 |

Phase 3 needs [Actions from outside](actions.md) phase 1 (`Act`, the registry, `channels` in `Snapshot`, about 3-4
days on its own) and its `volume`, `loudness` and `slot N pick` from phase 2 (2-3 days). Those are not counted here.

**Total:** phases 1-4 take 11-15 days, plus 5-7 days for actions.md phases 1-2 if they are not built by then: about
three to four weeks at this pace. Phase 5 is a project of its own.

**The cheapest useful path is phase 1 alone (4-5 days).** It replaces pavucontrol on the laptop on day one: every
control pavucontrol has but meters, the profile switch that doesn't pause browsers, a small window, no daemon needed.
It needs nothing of actions.md. The one thing it does worse than phase 3: a default set in the mixer is a default the
daemon follows, exactly as with pavucontrol today. Phase 2 (meters) comes next, because a mixer without meters feels
dead; phase 3 is where it becomes better than pavucontrol.

### Tests (per AGENTS.md, lean)

| What | Test | Where |
|---|---|---|
| `mixer_rows()`: the join of pulse and daemon, chips, slot and why, filter streams, show-all, known devices | pure, many cases, no Qt | `tests/gui/domain/test_mixer.py` |
| `route()`: which write goes through `Act` and which direct, for each daemon feature set | pure | `tests/gui/domain/test_mixer_writes.py` |
| `PulseBackend`: ports, capture volume, mute, move; the new fields of the snapshot | fake pulsectl connection | `tests/audio/test_pulse.py` |
| `LevelWatch`: union of clients, sharing with the `Desk`, stop after the grace period, a client that goes | fake `Capturer`, looptime, exact intervals | `tests/daemon/test_levels.py` |
| `Act` targets `output:`, `input:`, `card:`: delegate to the `ChoiceStrip`, else the backend | fake backend, a `ChoiceStrip` with choices | `tests/daemon/test_actions.py` |
| Codec of `WatchLevels`, `Levels` | round trip | `tests/live/test_codec.py` |
| The page: one happy path (a stream shows, a slider move reaches the fake backend once, coalesced) | one `Ui` test, `no_motion` | `tests/gui/quick/pages/test_mixer.py` |

No tests for the look of rows, compact geometry or the meter's drawing. No host audio: the GUI's backend comes from
`deps` (a fake there), the captures from a fake `Capturer`; `conftest.no_host` and `no_leaks` guard it.

## 6. Risks

| Risk | What could happen | Mitigation |
|---|---|---|
| 1. Cost of meters | 20 rows in view are 20 `pw-record` processes: memory (a few MB each) and wakeups (unmeasured) | capture only the rows in view, share with the `Desk`, stop when the window hides; measure in phase 2 before building the page part. If too costly: a small C helper (the project builds C with CMake already) with one PipeWire stream per target in one process. |
| 2. pulsectl limits | No links, no filter chains, no node params; WirePlumber restores PulseAudio peak streams at 0 % (why the meters use `pw-record`) | phases 1-4 need nothing beyond the pulse API; phase 5 needs native PipeWire. |
| 3. Two writers | The GUI writes levels directly while the daemon manages defaults and profiles | the table under "Writing": daemon features only through `Act`; direct only for what the daemon keeps no state of. Filter streams are not movable. |
| 4. Fighting the fader | A slider in the GUI and a hand on the fader at once | the motor holds still while touched; the last write wins, as with pavucontrol today. |
| 5. Startup time | The mixer window loads the editor's document and schema | the other pages are not built (`KeptLoader`); measure with `just probe` and add the start of `xtouch-daemon mixer` to it. The goal: on screen in under 0.5 s. |
| 6. The GUI's asyncio thread | `AudioLoader` is a plain thread today; a `PulseBackend` in it adds a loop and lifecycle | one loop in one thread, stopped and awaited on quit (`no_leaks` checks it in tests). |
| 7. Fast changing lists | A browser opens and closes streams per tab and sound | `KeyedListModel` by stream index; a row appears only after it existed 300 ms (open question 5). |

## 7. Open questions

1. **Start page and name.** Is "Mixer" the first page of the rail, and does `xtouch-daemon gui` open on it when no
   configuration exists yet (the laptop)? Or keep Slots first?
2. **A separate command.** `xtouch-daemon mixer` as an alias of `gui --page mixer`, or only the option?
3. **Tray.** A tray icon needs QtWidgets and a native menu; a mixer in a popup is forbidden. Leave it out, or a tray
   icon whose click only raises the mixer window?
4. **Without a daemon on the laptop.** Should the laptop run the daemon with the virtual device (then channels, choices
   and loudness work there too), or should the mixer work fully without one? Phase 1 works without; phases 3+ need it.
5. **Short streams.** Show a stream that lives less than 300 ms (notification sounds), or hide it as noise?
6. **The tab Channels.** Is it the place for choices and loudness, or should those be inline in Outputs and Playback
   (a choice is an output, a loudness filter belongs to the streams of its channel)?
7. **Monitor sources and filter streams.** Behind "Show all", or never?
8. **Phase 5.** Is native routing (links, virtual devices) wanted at all, or is phases 1-4 the mixer?
9. **Volume above 100 %.** Decided: a switch in the settings, on at first (150 %); channels end at their
   `max_volume`.
