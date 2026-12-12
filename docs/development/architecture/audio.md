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
