# Audio

How the daemon reads the sound server and measures the meters (`audio/`).

## Streams that are no applications

A virtual device of PipeWire (a filter chain, a loopback, echo cancellation) is a sink or source and a stream, which
share a `node.link-group`: `filter-chain-<pid>-<n>` for `libpipewire-module-filter-chain`, `loopback-...`,
`echo-cancel-...` or `combine-...` for the others. pipewire-pulse shows it in the proplist. `PulseBackend.snapshot()`
sorts each stream in this order: one with `xtouch.loudness` (the daemon's own loudness filters, also filter chains)
goes to `AudioState.filters`; one that `behavior.hide_streams` names by its link group is left out of `streams` and
`captures`; the rest are applications. The sinks and sources stay outputs and inputs. A change of the setting
(`set_hide_streams()`, on a reload) takes a new snapshot at once. The mixer has its own connection and doesn't read
the file: it takes the setting from the daemon's `Snapshot.hide_streams`, `"filters"` without a daemon.

## New streams

A stream that just started reads 0 % until WirePlumber restored the volume saved for its application: pipewire-pulse
shows it with its channels at 0 (3 to 90 ms in traces of games), the same as a saved 0. PipeWire tells them apart: the
stream's node has empty `channelVolumes` until then. `PulseBackend` marks a stream that comes at 0 not `ready`
(`audio/restore.py`, `Restores`) until its volume changes, or until `pw-dump -m <node>` shows its node with channel
volumes that are all 0 (about 50 to 100 ms, most of it the start of `pw-dump`). Without `pw-dump` it counts as it is
after `FALLBACK` (1 s), and the backend takes a snapshot again then. An `AppStrip` leaves a stream that is not ready
out (`_ready_streams()`): otherwise a strip without a volume yet takes the 0 and sets it on the streams that follow
(a game opens several short streams at its start), and WirePlumber saves it.

`behavior.new_app_volume` is WirePlumber's own setting `node.stream.default-playback-volume`, the volume of a stream
whose application has no saved volume (`audio/default_volume.py`). The daemon sets it with `wpctl settings --save` at
its start and when the file changes, never for a preview, and leaves it alone without the option. WirePlumber's
volumes are linear: the percent (PulseAudio's cubic scale) go in cubed, 50 % as 0.125.

## Boosts

A boost (`[boost]`, `audio/boost.py`) is a `pipewire -c <file>` of its own per sound device, like the loudness
filters: a filter chain of a `linear` gain per channel and the Compressor of LSP Plugins (mono or stereo, with the
stereo one limiting on the louder channel) as a peak limiter at -1 dBFS. For an output it is a sink
`xtouch_boost_<name>` and a stream to the output; for an input a passive stream from the input and a source
`xtouch_boost_<name>`. Both nodes carry `xtouch.boost` (the node name of the device), the sink or source also
`xtouch.boost.db`.

- `PulseBackend.snapshot()` hides the boost's sink or source and shows the device by its own name with the volume,
  Mute, balance, serial and node of the boost (`Device.boost`, `Device.boost_node`, `Device.endpoint`). Streams on the
  boost report the device, the boost's own streams are never applications (whatever `hide_streams` says), and the
  default is mapped. `AudioState.boosts` has what `Boosts` needs: the device's own volume, Mute and streams.
- Volume, Mute, balance, channels, the default and moves go to the boost (`_target()`); ports go to the device itself.
  `raw=True` skips the map: `Boosts` uses it to hold the device at 100 % and to hand back at the end.
- The volume is cubic, so G dB is a factor 10^(G/60) on the volume (`volume_factor()`). At the start the boost takes
  the device's volume divided by it, at the end the device takes the boost's volume times it.
- The boost's stream lingers (`node.linger`, `node.dont-fallback`) while its device is gone, so it links again when
  the card's profile comes back. During a switch of the profile (`_hold_default`), a boost sink of one of the card's
  outputs counts as the card's: its streams go to the hold sink and back to the new output's boost. Streams with
  `xtouch.boost` or `node.dont-fallback` stay where they are.
- A new value for a running boost sets the gain with `pw-cli set-param <node> Props`, without a restart. The node keeps
  the `xtouch.boost.db` it started with.
- The mixer writes `[boost]` itself (`gui/domain/boost_file.py`, debounced by `gui/quick/mixer/boost.py`): the
  daemon reloads the file and starts, stops or changes the boost.

## Filters and the reconciler

The loudness filters (`audio/loudness.py`) and the boosts (`audio/boost.py`) are both a `pipewire -c <file>` per
filter. What they share is `Filters` in `audio/filters.py`; the two add their graph, what happens to the streams at
the end (`_release()`), and the boost its handover of the volume.

- Each filter is a component of the daemon's `Supervisor`, named "loudness filter of browser" or "boost of
  <device>": a filter that ends, or whose program can't start (an `OSError`, also writing its file), starts again
  after 2 s, then 4, 8, ... up to 60 s (`BACKOFF`). It never stays dead, and one that backs off is in the status line,
  `Snapshot.failing` and the metrics. When the sound server comes back, every filter starts again at once, without a
  failure.
- At the end the streams go back first, then the filter waits until the sound server tells that they left
  (`LEAVE_TIMEOUT`, `LEAVE_SETTLE`), and only then its program ends. A filter switched off and on again meanwhile
  (the mixer's Boost box, two quick reloads) starts only after that end (`_ends`): two programs would share their
  nodes' name, and the end would clear the new one's state.
- A filter whose program runs but whose nodes are gone from the snapshot for 5 s (`NODE_GRACE`, e.g. its
  filter-chain module unloaded itself) gets SIGTERM and starts again at once, without the backoff of a failure. Its
  first nodes may take 30 s from its start (`FIRST_NODE_GRACE`): the plugins load slowly at login. A node whose process
  the snapshot doesn't tell counts as the filter's.
- WirePlumber never suspends the nodes of a filter (`STAY_LOADED`, `session.suspend-timeout-seconds = 0`). A
  filter-chain frees its plugins and loads them again when it plays after a suspend, and LSP Plugins can deadlock
  while one is loaded or freed (see `TODO.md`): the filter hangs, no sound comes out, and an output it is linked to
  stays silent too. The plugins are loaded once per start of the filter. An idle filter takes no CPU time, and
  the outputs and microphones sleep as they do without the property.
- A filter that ends while the sound server is lost (its scope unit stops with PipeWire, see below) is no failure: it
  starts again when the sound server is back.

### Filters outlive the daemon

A crash of the daemon must not be audible: the boost of your speakers and the loudness filters play on while systemd
starts the daemon again, and the next daemon adopts them. A `Launcher` starts each program out of the daemon's
reach; `filters.launcher()` picks one at the start:

- `SystemdLauncher`, while a user manager of systemd runs (`$XDG_RUNTIME_DIR/systemd/private` exists) and
  `systemd-run` is there, also for `xtouch-daemon run` in a terminal. systemd ends the whole cgroup of the daemon's
  service when it stops or crashes (`KillMode=mixed` sends the rest SIGKILL), so a child process would die with it.
  Each filter runs in a transient scope unit of its own instead:

    ```
    systemd-run --user --scope --quiet --collect --unit=xtouch-filter-<file>-<daemon pid>-<n>.scope \
        --description="xtouch-daemon: boost of <device>" \
        --property=PartOf=pipewire.service --property=After=pipewire.service -- pipewire -c <file>
    ```

    `systemd-run` moves itself into the new scope and becomes `pipewire`, so the program is still the daemon's
    child, with the same pid. `<n>` counts the starts of the daemon: each start is a unit of its own, so it never
    needs the name of one that still runs. The daemon never stops a unit by its name: one of a daemon before that it
    doesn't adopt (another configuration, or its node wasn't in the snapshot in time) still plays until the
    reconciler moved its streams and ended it. `PartOf=pipewire.service` stops the scope with PipeWire, whose
    restart takes the filter's nodes anyway; not `BindsTo=`, which would pull in `pipewire.service` and fail where
    PipeWire is no unit. A scope has no `Restart=`: starting the filter again stays the daemon's (`BACKOFF`).
    `systemd-run` that fails before it becomes the program (it ends, or still runs as itself after 5 s,
    `EXEC_TIMEOUT`: the user manager is gone, its socket left behind) makes that start run the program as
    `ChildLauncher` does, with the last line of its error output in the log.
- `ChildLauncher` otherwise: the program runs in a session of its own (`start_new_session`, standard input and
  output on `/dev/null`), so a Ctrl+C or the end of the terminal doesn't reach it.

Both run the program with `subprocess.Popen` and wait for it by its pidfd (`FilterProcess`), not with asyncio's
subprocesses, whose transport kills the process when it is closed or collected.

`config_of(pid)` tells the configuration file of a process from `/proc/<pid>/cmdline` if it is
`<its program> -c <file>`; `Filters.owns(pid)` holds when that file is one of its kind in this daemon's directory.

**Adoption.** The first start of a filter in a daemon (`Filters._adopt()`) looks for a program a daemon before left
running, independent of the launcher:

1. Its file is there (an orderly end deletes it), and holds what the daemon would write now. The daemon writes the
   file again (whole, through a temporary file) once `pw-cli` set a change (the decibels of a boost, the switch and
   profile of a loudness filter), never before: the file of a running filter is what it plays.
2. The snapshot has a node of the filter's node name whose process the daemon doesn't run (it waits up to 5 s for a
   connected snapshot, `ADOPT_WAIT`), newest first.
3. `Launcher.adopt(pid, file)` opens a pidfd of the process and only then checks that it runs `pipewire -c <file>`
   (`config_of()`): the pid of a process that ended could be another's by now.

An adopted program gets the same `Running` interface: its pidfd tells its end (its exit code is unknown, it is no
child), `terminate()` and `end()` send signals through the pidfd. It is among `Filters.pids()` from the snapshot on
that adopts it, so the reconciler sees it as the daemon's own. An adopted boost counts as settled (`Boosts._seen`):
the daemon before handed the volume over, a second handover would divide it again; while its adoption is undecided
no handover starts. A boost that starts anew hands over only once the snapshot has its own node (of a process in
`pids()`): the boost of a daemon before that still plays has another volume. A filter whose file holds another configuration, or whose process is not one of the daemon's
kind, is not adopted: a new one starts, and the reconciler moves the streams of the old one to it and ends it.

**Stop and restart.** An orderly stop (SIGTERM, `close()`) still gives the streams back and ends the filters, also
for `systemctl --user restart`: systemd stops the daemon with the same SIGTERM, and nothing tells it that a start
follows, so a restart drops out briefly as before. A stop because the surface or the slots failed too often
(`ComponentFailed`) under systemd (`INVOCATION_ID` is set), which starts the daemon again, is that signal:
`_shutdown(keep_filters=True)` calls `close(keep=True)`, which leaves the programs that are wanted, their streams and
their files for the next daemon; one that ends right then still ends. In a terminal nothing starts the daemon again,
so the filters end as at a stop. A crash that runs no shutdown at all (the watchdog's SIGABRT, a SIGKILL) leaves them
too.

After each snapshot the daemon runs `audio/reconcile.py`: `plan(state, wanted, ended, orphans)` is a pure function
of the snapshot, the processes of the daemon's filters (`Filters.pids()`), the boosts that took their volume
(`Boosts.settled()`), and the processes of hold sinks that ended and of filters the daemon owns but doesn't run. The
snapshot lists the daemon's nodes in `AudioState.nodes`: the sinks of the loudness filters, the sinks and sources of
the boosts and the hold sinks, each with its index, its streams and its process (a filter's: the `pipewire.sec.pid`
of its client, found by the node's `client.id`, never what the client tells itself; unknown without them). The plan
repairs:

- a node of a filter whose process the daemon doesn't run, e.g. of a daemon that crashed, with another
  configuration than the one wanted now, or a second one of the same name, after the node stayed 3 s
  (`FOREIGN_GRACE`): its streams move by index
  to the daemon's own node of that name (a move by name could land on either), else to the device itself (a boost)
  or the default output (a loudness filter); its `pipewire` gets SIGTERM once they left, or 5 s later
  (`EVACUATE_TIMEOUT`). Only a process that `Filters.owns()`, checked again right before the SIGTERM: the filters of
  another daemon (another runtime directory), of another program or in another pid namespace are left alone and
  logged once.
- a hold sink whose `xtouch.hold.pid` ended: it is unloaded. The hold sink of the daemon itself is the backend's,
  which clears it when it connects (a switch may run now).
- a boosted device itself that is not at 100 %, is muted, or is the default, and streams that play to it past its
  boost: back to 100 %, unmuted, the boost the default, the streams to the boost. While the boost is muted, the device
  is unmuted only after the streams left it, so nothing plays for a moment. Not before the boost took the
  volume of its device (`Boosts._hand_over()`), and not while it ends.

`Repairs` keeps the reconciler from fighting another program, e.g. pavucontrol that sets the device itself: the
first repair of a condition is at once and logged, one that comes back within a few seconds waits 1 s, then 2, 4,
... up to 60 s (`REPAIR_BACKOFF`), and the third in a row logs a warning once. A condition that was gone for 5 s is
new again (`QUIET`): WirePlumber makes the device itself the default each time your headphones connect, which is no
fight. A repair that waits is planned again when it is due, with the snapshot then.

## The meters

- **Passive, native captures.** The meters use `pw-record` with `node.passive = true`: a capture never wakes a
  device, never lights the microphone indicator, and never switches Bluetooth headphones into headset mode.
- **Native PipeWire streams on purpose.** WirePlumber 0.5.18 (PipeWire 1.6.10) restores captures of PulseAudio clients
  (`parec`, peak detection streams) at 0 % volume, so those would only get silence.
  - `state.restore-props = false` keeps WirePlumber from saving the captures at all.
  - `node.dont-reconnect = true` keeps a capture with its device or stream. WirePlumber makes a stream whose target
    is the default when it is linked follow the default (like PulseAudio), so without it the meter of the default
    output would show the next default output after Select.
- **Unbuffered.** `pw-record` runs under `stdbuf -o0` (coreutils). Buffered, its output comes in blocks of 4096 bytes
  (64 ms at 8 kHz), so the meters lagged and two meters of the same audio differed by up to that much. Unbuffered, it
  writes every cycle of the graph; the daemon takes the peak of every 20 ms.
- **Ends with its parent.** `pw-record` starts under `setpriv --pdeathsig TERM` (util-linux,
  `system.processes.dies_with_parent`): when the mixer or the daemon is killed (SIGKILL, the end of the session) and
  can't end its captures, the kernel ends them. Before, such captures ran on for days with nobody reading them. The
  `pw-metadata -m` of the pins and the programs of `watch` start the same way; a strip's `launch` doesn't (the
  application stays), nor a filter (a restart keeps it).
- **Low rate, usual graph rate.** A capture records at 8 kHz, which costs next to nothing, but asks the graph for
  48 kHz (`node.rate = 1/48000`), and PipeWire resamples for it. Without that, a meter that is the first stream on an
  output that starts sets the rate of the output: PipeWire picks an allowed rate that is a multiple of 8 kHz (e.g.
  16 kHz with `default.clock.allowed-rates = [ 48000 16000 ]`), and an S/PDIF receiver that gets 32 kHz plays
  nothing while the meters show sound.
- **In time with the ear.** A meter waits as long as its audio takes to the ear: Bluetooth headphones with AAC
  take about 264 ms. PipeWire puts that latency on every port that leads to the output, in its `Latency` param in
  the direction `Input` (the number a browser delays its video by). pipewire-pulse doesn't pass it on (`pactl` shows
  0), so `audio.latency.Latencies` follows the graph with one long-running `pw-dump --monitor` and keeps the latency
  of each output and playing stream, by node name and by serial. `Meter` holds a peak for that latency less its own
  (`OWN_LATENCY`, 60 ms: the chunk of 20 ms, a cycle of the graph and half of the 25 ms between two levels make 35 ms;
  by ear the meter still looked late, and early looks right sooner than late), and not at all under 30 ms (`HEARD_LATER`), so wired outputs are as before. Inputs never wait.
- **Stall restart.** WirePlumber links a passive capture only once and gives up when that fails, e.g. while Bluetooth
  headphones disappear and streams move. A capture that gets no audio for 3 s while its device or stream plays is
  started again.

## Meter points from the volume

Measured with PipeWire 1.6.10: a tone into a null sink, the volume and Mute of the test stream and sink set with
`pw-cli set-param`.

- A playback stream and an input apply their volume and Mute in their own node (audioconvert's channel mixer), before
  their output ports, so every capture of them is after both.
- audioconvert has monitor ports only on nodes with input ports (outputs, capture streams), not on playback streams or
  inputs, so there is no tap before the volume. `node.passive` changes only the scheduling.
- The monitor of an output is before its volume and Mute (`monitorVolumes` and `monitorMute` stay untouched unless
  `monitor.channel-volumes` is on). Hardware outputs have it off; a null sink made with `pactl load-module
  module-null-sink` has it on, so its monitor follows its volume.
- pipewire-pulse turns a PulseAudio volume v into the linear channel volume v³ (50 % is 0.125).

So the meters capture what they can and scale it with the volume the sound server tells (`meter.scale_of()`):

- **pre-fader** divides the audio of a stream or input by v³. The audio of a muted stream or input is gone, and its
  pre-fader level with it.
- **post-fader** multiplies the monitor of an output by v³ (0 while muted).
- The volume news is ahead of the captured audio, so after a change the division uses the loudest of the volumes of
  the last 0.3 s (`GAIN_SETTLE`): a fader pulled down must not light the clip LED.

Reference: `spa/plugins/audioconvert/audioconvert.c` (monitor ports in `reconfigure_mode()` only for
`SPA_DIRECTION_INPUT`; the monitor volume in `impl_node_process()`).

### A muted application has no pre-fader level

The pre-fader meter of a muted stream or input (or one at volume 0) stays dark, unlike on a hardware mixer. Ways
around it, none built:

- **A tiny volume instead of Mute.** Mute (and a fader at the bottom) could set a volume of about -100 dB instead:
  below what 16 bit can play, but the audio in the graph is float, so dividing it out would give the level back.
  Measured with PipeWire 1.6.12: a stream at `channelVolumes` 0.00001 delivers its audio exactly 100 dB lower, at
  0.0 or muted it delivers silence. Other mixers (pavucontrol, the application) would show the stream as not muted
  at 0 %, and a Mute set elsewhere still goes dark.
- **A null sink per channel.** The streams of a channel play into a null sink at full volume, whose monitor is before
  its volume; the sink's volume and Mute are the strip's, and a loopback plays it to the output. That is how mixers
  of streamers (Voicemeeter, Wave Link, Sonar, Pulsemeeter) and the routing of a DAW work, but it moves streams
  away from where WirePlumber put them and adds latency.
- **A tap before the volume in PipeWire.** audioconvert could offer monitor ports on playback streams and sources too,
  as it does on sinks. Requested in
  [pipewire#5636](https://gitlab.freedesktop.org/pipewire/pipewire/-/issues/5636) (2026-12-06), with the
  measurements; before it, no issue asked for it.
