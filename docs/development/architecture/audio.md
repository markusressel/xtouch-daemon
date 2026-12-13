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
- A `Launcher` starts the program; `ChildLauncher` runs it as a child of the daemon, so systemd ends it with the
  daemon's unit. Its `config_of(pid)` tells the configuration file of a process from `/proc/<pid>/cmdline` if it is
  `<its program> -c <file>`; `Filters.owns(pid)` holds when that file is one of its kind in this daemon's directory.
  A launcher that runs each filter as a unit of its own and adopts the units of a daemon before can take its place
  without a change to the rest.

After each snapshot the daemon runs `audio/reconcile.py`: `plan(state, wanted, ended, orphans)` is a pure function
of the snapshot, the processes of the daemon's filters (`Filters.pids()`), the boosts that took their volume
(`Boosts.settled()`), and the processes of hold sinks that ended and of filters the daemon owns but doesn't run. The
snapshot lists the daemon's nodes in `AudioState.nodes`: the sinks of the loudness filters, the sinks and sources of
the boosts and the hold sinks, each with its index, its streams and its process (a filter's: the `pipewire.sec.pid`
of its client, found by the node's `client.id`, never what the client tells itself; unknown without them). The plan
repairs:

- a node of a filter whose process the daemon doesn't run, e.g. of a daemon that ended without its stop outside
  systemd, or a second one of the same name, after the node stayed 3 s (`FOREIGN_GRACE`): its streams move by index
  to the daemon's own node of that name (a move by name could land on either), else to the device itself (a boost)
  or the default output (a loudness filter); its `pipewire` gets SIGTERM once they left, or 5 s later
  (`EVACUATE_TIMEOUT`). Only a process that `Filters.owns()`, checked again right before the SIGTERM: the filters of
  another daemon (another runtime directory), of another program or in another pid namespace are left alone and
  logged once.
- a hold sink whose `xtouch.hold.pid` ended: it is unloaded. The hold sink of the daemon itself is the backend's,
  which clears it when it connects (a switch may run now).
- a boosted device itself that is not at 100 %, is muted, or is the default, and streams that play to it past its
  boost: back to 100 %, unmuted, the boost the default, the streams to the boost. Not before the boost took the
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
