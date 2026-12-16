# Live view

The GUI shows the strips as the device shows them right now, which only the daemon knows. `xtouch-daemon run` serves
that on the Unix socket `$XDG_RUNTIME_DIR/xtouch-daemon.sock` (mode 0600, next to the runtime file of
`system/instance.py`) for as long as it runs (`live/`).

## Snapshots

- **Whole states, one JSON line each.** A client gets the whole state when it connects and again whenever something
  changed. A line is about 8 KB; a state rather than changes means a client that connects late or misses one needs
  nothing else. `version` changes when a line means something else; new fields are optional with a default, so they
  keep it. A client that asks for it gets [the stream](#the-stream) instead: the whole state once, then only what
  changed.
- **Pushed, not polled.** Nothing runs on a timer: what changes a snapshot calls `LiveServer.changed()` (the
  `Surface` for every message to and from the device and its connection, the sound server, the voice chat, each step
  of the slots, the MQTT bridge, the requests, a reload and the end of a preview). The snapshot goes out once the
  event loop is through with what it does at that moment, so what changes together goes out together, as often as
  things change. One that tells nothing new (see below) is not sent. The views of the twins go out the same way, from
  their own surfaces and steps; reality reaches a twin when it changes.
- **What moves by itself is told once.** A meter is sent with the level it was set to and when (`meter_at`), a fader
  that glides with its position, speed and target at a tick of its motor (`Glide`), as `time.monotonic()`
  (`Surface.now()`), which is the same clock in the GUI on this machine. The GUI draws the fall and the glide at the
  rate of the screen (`meter_now()`, `fader_now()`, the same steps as the daemon's motor drive,
  `hardware.strip.glide_step()`, a FADER_TICK each).
- **A glide is told at its first tick.** The first tick of a course (a start, a new target, smooth time or ease-in,
  or a move from elsewhere: a hand, a connect, the wave of `show`) and the arrival call `changed()`. The ticks in
  between go to the device with `Surface.send(..., tell=False)` and build no snapshot. Every snapshot until the next
  one shows the glide from that told tick, so they are all the same and none is sent again. The motor follows the
  same clock: a tick that comes late (a busy event loop) does the steps that are due since the told tick
  (`Strip._due()`), so the fader is where the GUI draws it. The target sent again after the arrival
  (FADER_CONFIRM_DELAYS) tells the live view only where the mirror shows the fader elsewhere (after a touch). So a
  moving fader costs a line when it starts and one when it arrives, a meter a line per peak (10 a second while it
  plays), a dark meter none.
- **A meter builds only the strips.** A level of a meter changes nothing but the strips: `Surface.send_meter()` calls
  `on_meter`, the daemon `LiveServer.strips_changed()`, and the snapshot is the last one with the strips built anew
  (`strip_states()`).
- **What it has:**
  - the strips: the LCD lines and backlight, the LEDs, the ring, the fader and whether it is touched, the meter. They
    are the `Surface`'s mirror of the device (a `SimulatedDevice`): what reached it, with the motors and meters moving
    as on the device;
  - whether the device, the sound server and the broker are connected, and whether the device is the virtual one;
  - the `fingerprint()` of the configuration in use;
  - `slots` (`SlotsState`): the mode and the one picked by hand; per slot the candidate, channel, pool, member and
    why; per state its value, `since`, `source`, override and the delay that runs; per pool the members that wait; per slot,
    channel and member what holds it (`HoldView`: the reasons and the timer, from `slots/holds.py`) and, for a slot,
    what it would show without it (`then`); the applications without a stream that the slots still keep (`kept`,
    `KeptApp`: a paused player, the `hold` of a pool, a present channel; feature `kept`), so the mixer keeps their
    rows at least as long;
  - `sounding`: the ids of the channels with sound right now (`slots/sounding.py`), from what the sound server and
    the voice chat tell: an output or input that is running, an `apps` channel with a stream that is not paused, a
    `person` who talks. The GUI animates them; an animation runs on its own clock, so it costs no lines;
  - `preview`, `simulated` and `features` (what the daemon takes: `mode`, `override`, `play`, `preview`, `situation`,
    `on_device`, `test`, `log`).
- **The devices it saw.** A line of its own, `{"known_devices": [...]}` (`KnownDevices`), when a client connects (if
  there are any) and whenever they change: every output and input the sound server had, with its card, the profile
  the card was in and when it was there last (`daemon/device_memory.py`, kept in `devices.json` of the state
  directory, forgotten after 90 days). With them, apart in `volumes` (in the same order, so a client from before
  them reads the line as it did), the volume and Mute each had when it went last (kept while it stays only every
  hour, not at every step of its volume). The GUI suggests them while they are not there, the mixer shows the
  volume on a choice that isn't there; the CLI skips the line.
- **Applied or not.** The fingerprint is a hash of the whole configuration (secrets included). The GUI compares it
  with the one of the saved file, so it can say whether the daemon took the file instead of assuming a reload worked
  (it keeps the old configuration when the new one has errors or a changed `[mqtt]`).

## The stream

A whole snapshot for every level of a meter is 8 KB, 10 times a second while sound plays, which the GUI decodes
whole. The device's meters change 40 times a second; a change of the strips alone waits for `STRIPS_INTERVAL`
(0.1 s) after the last snapshot (`LiveServer.strips_changed()`), so the GUI still gets 10. A client that asks for the stream gets only what changed (`live/stream.py`), after the push API of fan2go:

- **Asked for, never assumed.** The daemon offers it in `features` (`stream`) of the first snapshot, which every
  client gets. A client that knows the stream answers `{"request": "stream", "version": 3}` (`StartStream`); the
  daemon takes it from any client, as it tells nothing a snapshot doesn't. A daemon from before offers nothing, so
  a newer GUI gets whole snapshots from it; a GUI from before never asks, so it gets whole snapshots from a newer
  daemon. The lines of the stream carry `"version": 3`, which a client from before skips like any line of another
  version. A client that asks for another version gets an error reply and whole snapshots on, so a newer GUI
  falls back to them.
- **The events.** One JSON line each, with `"stream"` for its kind, `generation` and `seq`:
    - `snapshot`: the whole state (`StreamSnapshot`), first, and again with every new `generation`;
    - `strip`: the whole state of one strip (`StripChanged`, `index` from 0), when it changed other than in its
      meter (a glide is told from its tick, so it changes only with its course);
    - `meters`: the level of each meter and when it was set, `[[level, meter_at], ...]` (`MetersChanged`), about
      250 bytes;
    - `part`: one part of the snapshot (`PartChanged`) with its fields by name: `slots` (the slots and `simulated`),
      `channels` (with `hide_streams` and `meter_smoothing`), `sounding`, `voip`, and `daemon` (the rest: the connections, the
      configuration, the preview, the test, Home Assistant, what failed). `PARTS` lists them; a test checks that
      every field of `Snapshot` is in one, so a new field needs a place.
- **Found by comparing.** The daemon builds the snapshot as for the others (or only its strips, for a meter) and
  `StreamSource` compares it with what the clients have, part by part and strip by strip. Each event is encoded
  once, and the same bytes go to every client of the stream.
- **`generation` and `seq`.** `generation` changes with the fingerprint of the configuration (a reload, a preview);
  the daemon sends the whole snapshot then, and the events of another generation don't apply. `seq` counts the
  events up; a client may see gaps (see below). A `Follower` (the client's side) that gets an event of another
  generation, or one whose `seq` isn't higher than the last, asks for the stream again and gets a new snapshot. On
  one connection that doesn't happen, unless a daemon is wrong.
- **Written at once, queued while behind.** The events go to the client as soon as they are made, in order with
  the replies, views and log lines written around them. Only while more than `STREAM_BUFFER` (16 KB) waits for the
  client do they wait in its `StreamQueue`, until it read that (`_pump()`). A newer event of the same key replaces
  the waiting one and goes to the end: the meters, a strip by its index, a part by its name; a `snapshot` replaces
  everything. So the queue stays short however slow the client is, and it gets the newest state of each part. A
  client that stays behind for `STALL` (5 s) is dropped. One that reads nothing at all fills the buffer of its socket
  in the kernel first (some 200 KB, about a minute of meters), so it goes after a minute or so.
- **Put together again.** `LiveView` (the window and the mixer) hands every line to its `Follower`, which applies
  the events to its last snapshot (`dataclasses.replace`) and hands on a whole `Snapshot`, as before: nothing
  after `LiveView` knows the stream. The CLI reads whole snapshots.
- **Not in the stream.** The views of the twins, the replies, the devices the daemon remembers and the log go as
  before, also to a client of the stream.

## Requests

A client may send requests, a line of JSON each. Otherwise the GUI changes the daemon through the file and a reload.

| Request | What |
|---|---|
| `{"request": "mode", "mode": "gaming"}` | Picks a mode (`auto` gives it back to the rules, `"+1"` the next). |
| `{"request": "override", "state": "call", "value": "on"}` | Overrides a state (`auto`, `on`, `off`). |
| `{"request": "play", "event": "fader_moved", "strip": 2, "value": 8000}` | A hand from the GUI: taken by the `Surface` as if the device sent it (`Surface.play()`), while a device is connected. Also `fader_touched` (`touched`), `button_pressed` (`button`, its note, and `pressed`), `encoder_turned` (`steps`), `encoder_pressed` (`pressed`). No answer. |
| `{"request": "forget_device", "name": "bluez_output.1", "direction": "output"}` | Forgets a device it saw (Delete in the list of the GUI). The clients get the devices again. No answer. |
| `StartPreview`, `KeepPreview`, `EndPreview` | The [live preview](#live-preview). |
| `StartTest`, `KeepTest`, `EndTest` | The test of the device (`hardware/selftest.py`): the `Surface` lends the test its own strips (`Surface.lend()`), the strips of the slots keep what is drawn on them without showing it until `take_back()`. Answered with a `Reply` of kind `test`; `test_ended` tells why the daemon ended it (timeout `TEST_TIMEOUT`, device gone, a preview on the device, another client). The snapshot says `test`. |

| `{"request": "watch_log"}`, `{"request": "end_log"}` | The [log](#log) of the daemon, for the window Log of the GUI. |
| `{"request": "stream", "version": 3}` | [The stream](#the-stream): changes instead of whole snapshots. Of any client. |

- **Of the user only.** The daemon takes requests only from processes of its own user (`SO_PEERCRED`: root can connect
  to a socket of mode 0600), in lines of at most `MAX_REQUEST` (1 MiB): a longer one ends the connection.
- **Never in the way.** Clients get only non-blocking writes. One that falls behind by more than `MAX_BUFFER` is
  dropped (it can connect again), and a socket that can't be made is logged: the daemon runs on without the live
  view, whose end doesn't stop it.

The GUI reads the socket with a `QLocalSocket`, without a thread, and connects again while the daemon runs. Without a
daemon it shows what the file would show, and says so.

## Log

The window Log of the GUI shows the log of the daemon, whether it runs as the service (the journal) or in a terminal
(`live/log.py`). The design: [The log in the GUI](../design/log-viewer.md).

- **Kept in memory.** `xtouch-daemon run` attaches a `LogBuffer` to the root logger before anything else: a
  `logging.Handler` that keeps the latest `LOG_SIZE` (1000) records as `LogEntry` (`seq`, `time`, `level`, `logger`,
  `message` with its traceback), the ones the terminal or the journal get, at the daemon's `--log-level`.
- **Sent while watched.** `WatchLog` gets the records kept, as a line `{"log": [...], "backlog": true}`, then every
  new one in lines `{"log": [...]}`, until `EndLog` or the end of the connection. The `LiveServer` handles both
  requests itself, not the daemon (`LogRequest`; the daemon's are `DaemonRequest`). The GUI asks only while its window
  Log shows, and again on a new connection; a backlog starts it over.
- **Cheap when nobody watches.** A record costs its message and a place in a deque. With a watcher the buffer calls
  `LiveServer._logged()`, which goes through `call_soon_threadsafe` (other threads log too, e.g. `system/launch.py`)
  and sends what came since in one line per client, once the event loop gets to it. A client that falls behind is
  dropped as for the snapshots; `seq` shows a gap if records left the buffer before they were sent.
- **Of the user only**, like the requests: the log may name files, devices and people of the user. The daemon never
  logs secrets (the MQTT password is a `SecretStr`).

## Virtual twin

The preview "In the GUI" runs on a twin per client (`daemon/twin.py`, `Daemon.preview_on_twin()`). `Twin` and
`Daemon` are both a `Rig` (`daemon/rig.py`: the `Desk`, `SlotEngine` and `SlotMixer` of a configuration on one
surface, and the loop that steps them). The twin's rig is on a `Surface(port=NoPort())`, an in-memory `TwinBackend` and
a `DemoProvider` as voice chat. It is built from the `Config` and the real `Names` (applications, people, devices, used
as stand-ins first) only, so it touches nothing real. Its mode and overrides come from the situation only: the chord,
controls and requests change nothing on it (`SlotEngine.fixed`). `slots/world.py` turns a `Situation` into its sound
server and people (`world()`); without a situation the twin runs the world of now by its names (`world_of_now()`) with
the real mode and states (`Daemon._situation_now()`), and follows them. Its view goes as a separate line
`{"twin": ...}` to its client only (`LiveServer.tell_view`); `Play(event, preview=True)` is a hand on it.

## Live preview

The GUI can make the daemon run the configuration of its editor before it is saved, and a situation of Simulate, on
the device or on a twin of its own (`gui/quick/live_preview.py`; the daemon's side is `Daemon.preview()` and
`Daemon.preview_on_twin()`). The design: [Previews, in the GUI or on the device](../design/previews.md).

- **The whole text.** `StartPreview` carries the TOML text the GUI would save (`SlotsDocument.render()`). The daemon
  reads it with `parse_config()`, so the errors are those of `check-config`, and runs it like a reload: a new mixer on
  the same surface, sound server and broker, carrying states, overrides and the mode picked over by id. The file is
  never written. A text with errors, or a changed `[mqtt]`, is answered with the reason, and what runs keeps running.
  The GUI sends 300 ms after the last edit, and only a document without problems.
- **Where.** `StartPreview.on_device` (true for a GUI of 0.1.0, which knows no other place): on the device, or on
  the client's twin. Sent again to the other place, the preview moves: the twin ends, or the device runs the file
  again. `KeepPreview` and `EndPreview` cover both.
- **A situation.** `StartPreview` may carry a `situation` (`slots.outcomes.Situation`), with or without a `config`
  (None: the file's). The `SlotEngine` runs it in a second `Simulation` (`what_if`); see the design for the rest.
- **Replies an old GUI ignores.** The daemon answers with lines without `version` (`{"reply": "preview", "ok": ...,
  "message": ...}`), which an older GUI skips like lines of another version. A daemon from before tells no `features`
  and ignores requests, so the GUI keeps its preview off.
- **Always back to the file.** The preview ends (on the device, and the twin) with `EndPreview`; when the connection of its client ends; after
  `PREVIEW_TIMEOUT` (10 s) without a request (the GUI sends `KeepPreview` every 3 s, so a window that hangs with its
  connection open ends it too); and when the file is loaded: on a reload, and when the file changes on disk (checked
  every second; a twin goes on, it doesn't use the file). A twin also ends when its task fails. The client is told
  why (`{"reply": "ended", ...}`). The configuration of the file is kept in memory
  (`Daemon.file_config`), so a file that became unusable meanwhile does not keep the preview running.
- **One on the device at a time.** A second client takes the device over, and the first one is told: the window
  someone works in wins over one that was left open, and goes back to its twin. Twins: one per client, no limit.
- **Visible.** The status line of systemd ends with "previewing unsaved changes of the GUI", the log tells when a
  preview starts and ends and why, and the GUI shows a pill.
- **Home Assistant entities survive it.** A reload removes the entities of removed channels (an empty retained
  discovery message, which also deletes them from the entity registry). A preview doesn't:
  `MqttBridge.set_entities(..., preview=True)` only stops driving the entities it doesn't have, which stay with their
  retained states. The next configuration that is no preview removes what it doesn't have; entities only a preview
  had also lose their retained state, so a preview leaves nothing behind. The mode select gets the modes of the
  preview.
- **Secrets stay with the user.** The text carries the secrets of the file. The GUI sends it only to a daemon of its
  own user (`SO_PEERCRED` on its end too), and the runtime directory is the user's own (`$XDG_RUNTIME_DIR`, or a
  directory of mode 0700 in the temporary directory).
