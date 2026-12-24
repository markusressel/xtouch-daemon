# Commands

| Command | What it does |
|---|---|
| [`xtouch-daemon run`](#run) | Runs the daemon in the foreground. |
| [`xtouch-daemon check-config`](#check-config) | Validates the configuration, describes its channels and shows what the slots show when. |
| [`xtouch-daemon reload`](#reload) | Loads the configuration file into the running daemon and says whether the daemon runs it. |
| [`xtouch-daemon init-config`](#init-config) | Writes the example configuration. |
| [`xtouch-daemon schema`](#schema) | Prints the JSON Schema of the configuration, for editors. |
| [`xtouch-daemon presets`](#presets) | Lists the presets and the names each one stands for. |
| [`xtouch-daemon agent-guide`](#agent-guide) | Prints a guide for coding agents that edit the configuration for you. |
| [`xtouch-daemon list-devices`](#list-devices) | Lists outputs and inputs with their ports, and the sound cards with their profiles. |
| [`xtouch-daemon list-apps`](#list-apps) | Lists the applications that play, and which channel or slot takes each one. |
| [`xtouch-daemon test`](#test) | Tests the LCDs, LEDs, rings, meters and faders, then shows what happens on the control surface. |
| [`xtouch-daemon virtual-device`](#virtual-device) | Runs a virtual X-Touch Extender, for trying the daemon without a physical control surface. |
| [`xtouch-daemon status`](#status) | Shows what the running daemon shows on each strip now, and its connections. |
| [`xtouch-daemon mode`](#mode) | Shows the running daemon's mode, or picks another one. |
| [`xtouch-daemon sleep`](#sleep) | Puts the control surface to sleep or wakes it: the LCDs and lights go off, the faders stay. |
| [`xtouch-daemon channel`](#channel) | Shows the channels of the running daemon, or changes one: its choice, volume, Mute or even loudness. |
| [`xtouch-daemon why`](#why) | Says why a slot shows what it shows, or where a channel is and why. |
| [`xtouch-daemon mumble-plugin`](#mumble-plugin) | Shows, builds or installs the Mumble plugin for the strips of people. |
| [`xtouch-daemon teamspeak-plugin`](#teamspeak-plugin) | Shows, builds or installs the TeamSpeak plugin for the strips of people. |
| [`xtouch-daemon install-service`](#install-service) | Sets the daemon up as a systemd user service. |
| [`xtouch-daemon gui`](#gui) | Edits the configuration in a window. |
| [`xtouch-daemon simulate`](#simulate) | What the slots of a configuration show in a situation you give it. |
| [`xtouch-daemon observe`](#observe) | Records what plays, records and runs, for `simulate --replay`. |

Every command takes `-h`/`--help`. `xtouch-daemon -V` (`--version`) shows the version.

`-c FILE` (`--config FILE`) selects the configuration file, written after the command name
(`xtouch-daemon check-config -c FILE`); the default is `~/.config/xtouch-daemon/config.toml`. Only `run`,
`check-config`, `list-apps`, `test` and `gui` take it. (`simulate` and `init-config` take the file as an argument.)

`--json` prints JSON instead of text, for scripts and coding agents. `check-config`, `reload`, `presets`, `list-devices`,
`list-apps`, `status`, `mode`, `sleep`, `channel`, `why` and `simulate` take it; see [JSON output](#json-output).

As root, every command except `schema` and `simulate` fails: the daemon and the tools around it run as your user.
A configuration file that other users can change is an error too, see
[Configuration](../configuration/index.md).

## `run`

```shell
xtouch-daemon run [-c FILE] [-l LEVEL] [--virtual-device]
```

Runs the daemon in the foreground. `install-service` sets it up as a systemd user service instead.

| Option | Meaning |
|---|---|
| `-c`, `--config FILE` | The configuration file. |
| `-l`, `--log-level LEVEL` | `debug`, `info` (default), `warning` or `error`. `debug` also logs the MIDI messages of the control surface that the daemon has no use for. |
| `--virtual-device` | Drives the [virtual device](#virtual-device) instead of the physical control surface, as `[device] virtual = true`. |

The daemon notes its process and configuration file in `$XDG_RUNTIME_DIR/xtouch-daemon.json` while it runs, and
serves what the control surface shows on `$XDG_RUNTIME_DIR/xtouch-daemon.sock` for the [GUI](../guides/gui.md). A second
daemon prints the process of the first and exits.

A file with errors ends the daemon with exit code 1, unless it has a copy of the last version of that file that
loaded: then it runs that copy (see
[A file with errors at the start](../configuration/index.md#a-file-with-errors-at-the-start)). The copy belongs to one
file: a daemon with another `-c FILE` doesn't run it, but its own start replaces it.

The daemon logs a warning when its event loop was blocked for 0.5 s or more. Under systemd's watchdog it tells systemd
`WATCHDOG=1` every second (see [`install-service`](#install-service)); in a terminal it doesn't. A crash in native code
or a `SIGABRT` prints the stacks of all threads to stderr.

A part of the daemon that fails (a bug, or a library that raises) is logged with its traceback and starts again after
1 s, then after 2, 4, ... up to 60 s; once it ran for 30 s, the next failure waits 1 s again. Meanwhile the status line
names it, e.g. `meters backing off (3 restarts)`, and the other parts go on: a failing meter doesn't stop the faders.
Only the connection to the control surface and the loop of the slots end the daemon, after 5 failures within 60 s,
with exit code 1; under systemd the unit starts it again. A bug in one strip is logged, and the other strips go on. A
reload whose configuration can't be run keeps the configuration before, like a file with errors.

No other program can make the daemon hang: each call to one has a deadline. When the sound server doesn't answer a
call within 5 s (10 s for a card's profile switch), the daemon counts the connection as lost and connects again, as
after a restart of PipeWire; the strips show `off` meanwhile. The next connection unloads the hold sink that a switch
of the daemon left behind; a hold sink of another process that still runs (the mixer in the middle of a switch)
stays. A media player that doesn't answer within 2 s is skipped until it answers again. The log has the
first timeout of a streak, and the [metrics](metrics.md) count each one (`xtouch_timeouts_total`).

The stop takes at most 28 s, below systemd's 30 s (`TimeoutStopSec`), after which systemd would kill the daemon. It
has three parts:

- The steps before the shutdown sequence take at most 16 s together. The loudness filters and the boosts end first
  (at most 8 s each), so that the streams go back to their output before the filters end and no browser pauses.
  Stopping the parts of the daemon may take 6 s, every other step 5 s. A step that takes longer is logged by its
  name, e.g. `Stopping: closing EasyEffects took longer than 5 s, the stop goes on`, and the next step starts. Once
  the 16 s are used up, the steps left are skipped, and the log names them.
- The shutdown sequence (at most 4 s) and closing the control surface (at most 6 s) have 10 s of their own, so the
  strips go dark and the faders go down however long the steps before took.
- What still runs then gets 2 s to end, then the daemon exits with code 1 and the log names it.

Signals:

| Signal | Effect |
|---|---|
| `SIGHUP` | Reloads the configuration (`systemctl --user reload xtouch-daemon`), see [Applying changes](../configuration/index.md#applying-changes). |
| `SIGTERM`, `SIGINT` | Stops: the strips go dark as [`[device] shutdown`](../configuration/behavior.md#startup-and-shutdown-sequences) says (by default from the right) and the faders go down. |

## `check-config`

```shell
xtouch-daemon check-config [-c FILE] [--all] [--diff OLD] [--live]
```

Validates the configuration, describes each channel and shows a table of what the slots show in which states.
Without a file at the default path it checks the example configuration, which the daemon runs then. It needs no running daemon. Example output:

```
/home/me/.config/xtouch-daemon/config.toml: valid
Channels:
  out: 'Speaker' output alsa_output.pci-0000_11_00.4.analog-stereo, select makes it the default (cyan, rec: recording, solo: off, encoder: balance)
  mic: the default input (red, rec: recording, solo: off, encoder: balance)
  browser: 'Browser' applications @browsers (firefox, chromium, ...) (yellow, rec: recording, solo: off, encoder: media)
  lamp: 'Living' Home Assistant, entities *.*_lamp_* (yellow)
What the slots show:
when     1    2        3     4-8
default  out  browser  auto  auto
call     out  browser  mic   auto
```

The line of a channel says what it is: its label (`'Speaker'`), its kind (`output`, or `Home Assistant` for a
`homeassistant` channel, whose entities are `*.*_lamp_*`) and its output, input or applications. The brackets say how
it looks and what its controls do: the color of the LCD (`cyan`), what the LED of Rec and Solo shows (`rec: recording`
lights while an application records, `solo: off` never lights) and what the encoder edits (`encoder: balance`, or
`media` for the media player of an application).

In the table, the column `when` names the situation: `default` when no mode and no state is on, else the mode or
state that is on (here `call`). The other columns are the slots 1 to 8 (equal neighbors are joined: `4-8`). A cell is
what the slot shows: a channel (`out`), or the pool `auto`.

A channel with [`choices`](../configuration/channels/devices.md#choices) lists them, e.g.
`output: Phones, Speaker or Buds (Select switches)`. A channel whose meter shows the level after its fader
(`meter_point = "post_fader"`, see [Meters](../configuration/channels/index.md#meters)) says `meter post-fader`.

For a [custom channel](../configuration/channels/custom.md) the line names each part that has a binding and the shell
command it runs. With `targets`, a line per target follows with the commands as they run for that target, e.g.
`Left: fader.set sysctrl display redshift brightness -d DisplayPort-1 -b '{value}'`.

The table has a row for each combination of modes, states and channels that are there or not (for each `present`
in a condition, e.g. `buds absent`). With more than 12 rows, `check-config` shows only the
situations that differ from `default` in one thing and says how many it left out; `--all` shows every combination.

A file with errors names the place of each one and its line, e.g.
`channel.mic (line 12): label: String should have at most 7 characters`, with what is likely meant where it can be
guessed (`browsr is no channel or pool (did you mean browser?)`), and the command fails. After the table, `Notes:`
lists candidates that can never show and people with no slot to sit on. `["auto", "browser"]` is such a candidate:
`auto` always has something for the slot, so `browser` below it never comes up.

`--diff OLD` compares the file with the configuration in the file `OLD`, e.g. a copy from before an edit. It lists
the channels that were added or removed, the options of each channel that changed (an entry of `choices` by its
label), and each slot that shows something else, with the situations in
which it does. A change that is the same in several situations is one line that names the first three (`--all`
names all of them):

```
$ cp ~/.config/xtouch-daemon/config.toml ~/.config/xtouch-daemon/config.before.toml
$ # edit the file: slot 3 shows the microphone in a call
$ xtouch-daemon check-config --diff ~/.config/xtouch-daemon/config.before.toml
...
Changes against /home/me/.config/xtouch-daemon/config.before.toml:
  channel mic added
  channel out changed: solo.press, choices[Phones].max_volume
  slot 3 auto -> mic: when call; call, browser absent
  new, shows out, browser, auto, auto, auto, auto, auto, auto: when gaming
```

A `new` line is a situation that only the new file has, here the new mode `gaming`; `gone` is one that only `OLD`
had.

`--live` checks the file against this machine as well, with the sound server running, and lists the findings under
`This machine:`:

- an output or input that a `device` or a choice names and that isn't there now, with the name it likely means
  (Bluetooth headphones that are off show up here too),
- a `card` that isn't there, and a `profile` that its card doesn't have,
- an output or input that no channel names, and which slot shows it all the same,
- an application that plays now and has no channel of its own, and where it goes.

```
This machine:
  out: choice 'Phones': device alsa_output.usb-headset matches no output now (did you mean alsa_output.usb-Headset?)
  input alsa_input.usb-webcam (Webcam Microphone) has no channel; no slot shows it
  Spotify plays and has no channel; goes to an auto slot
```

A choice with a `card` and a `profile` whose card runs another profile now is no finding: its output or input
appears once Select switches the card to the profile.

## `reload`

```shell
xtouch-daemon reload [--json]
```

Tells the running daemon to load the configuration file now, waits until it did, and says whether the daemon runs
the file: `loaded`, or `running already, unchanged` for a file the daemon runs already (then it loads nothing, and a
preview of the GUI goes on). A file with errors prints the errors, as `check-config` tells them, and the command fails
with exit code 1: the daemon keeps the configuration it ran before. The daemon also loads a changed file by itself
a moment after you save it (see [Applying changes](../configuration/index.md#applying-changes)); `reload` is for a
script or a coding agent that has to know the result.

The exit code tells what happened: 0 the daemon runs the file, 1 the file has errors, 4 no daemon runs, 5 the daemon
is older than the command and needs a restart.

## `init-config`

```shell
xtouch-daemon init-config [PATH] [-f]
```

Writes the example configuration with [channels, states and slots](../configuration/slots.md) to
`~/.config/xtouch-daemon/config.toml`, or to `PATH`. If the file exists already, the command fails and leaves it
alone; `-f` (`--force`) overwrites it.

## `schema`

```shell
xtouch-daemon schema > ~/.config/xtouch-daemon/config.schema.json
xtouch-daemon schema --bridge
```

Prints the [JSON Schema](../configuration/index.md#editors-and-ai-assistants) of the configuration of the installed
version. Editors with a TOML language server complete the options from it and show their help. `--bridge` prints the
schema of the [voice chat bridge](voice-chat-bridge.md) instead, for plugins of other voice chat clients.

## `presets`

```shell
xtouch-daemon presets [SEARCH] [--json]
```

Lists the [presets](../configuration/presets.md) and the parts of names each one stands for: `streams` in `match`
and `apps`, `processes` in `processes`. With `SEARCH`, it lists only the presets whose name, description or parts
contain it, ignoring case. That tells you whether a preset takes an application:

```
$ xtouch-daemon presets spotify
@music: Music players
    streams: spotify, rhythmbox, strawberry, ...
    processes: spotify, rhythmbox, strawberry, ...
```

When no preset has it, the command fails and suggests the name itself, e.g. `match = ["spotify"]`.

## `agent-guide`

```shell
xtouch-daemon agent-guide
```

Prints a guide for a coding agent (Claude Code, Codex, ...) that edits the configuration for you: the words of the
configuration, the commands to run before and after an edit, what to ask you, and the common mistakes. It matches
the installed version. See [Coding agents](../guides/coding-agents.md).

## `list-devices`

```shell
xtouch-daemon list-devices [--snippet]
```

Lists the outputs and inputs with the node names to use as `device`, their descriptions, volumes and states (`boost +10 dB` for one with a [boost](../configuration/behavior.md#boost)); `*`
marks the defaults. Under each are its ports, e.g. speakers and headphones, for `port` of
[`choices`](../configuration/channels/devices.md#speakers-and-headphone-jack). Then it lists each sound card with its outputs, inputs and profiles, for `card` and `profile` of
[`choices`](../configuration/channels/devices.md#choices) and for
[`profiles`](../configuration/channels/devices.md#profiles); `*` marks the active ones. `--snippet` prints a
`[channel.<id>]` for each output and input instead, ready to paste into the file (Bluetooth headphones by a wildcard
like `bluez_output.*`):

```
Outputs:
  * alsa_output.pci-0000_11_00.4.analog-stereo
      Family 17h/19h HD Audio Controller Analog Stereo, 64%, running
      * port analog-output-headphones (Headphones)
        port analog-output-lineout (Line Out, unplugged)
Profiles of alsa_card.pci-0000_11_00.4, Family 17h/19h HD Audio Controller (alsa_output.pci-0000_11_00.4.analog-stereo):
  * output:analog-stereo+input:analog-stereo
      Analog Stereo Output + Analog Stereo Input
    output:iec958-stereo+input:analog-stereo
      Digital Stereo (IEC958) Output + Analog Stereo Input
```

## `list-apps`

```shell
xtouch-daemon list-apps [-c FILE]
```

Lists the applications that play now: their names (and aliases), the [presets](../configuration/presets.md) they are
part of (e.g. `Brave (@browsers)`), binaries and volumes, and where each one goes: the `apps` channel that has it,
an `auto` or `apps` slot, "ignored" (`exclude` of `[pool.apps]`) or no slot. Use the names and binaries, or the
presets, for `match`, `exclude` and `[aliases]`.

## `test`

```shell
xtouch-daemon test [-c FILE] [--no-events] [--virtual-device]
```

Lights up everything on the control surface and moves the faders. Then every strip answers its own controls, until Ctrl+C, so
you can check each LED, the ring, the colors, the motor and the touch of every fader:

| Input on a strip | What the strip shows |
|---|---|
| Fader moved | The meter follows the fader. |
| Fader touched, let go | `touch`, `let go` |
| Rec, Solo, Mute, Select pressed | Its [LED](../configuration/strip/leds.md) goes on, flashing, off (`mute on`, `mute fl`, `mute off`). |
| Encoder turned | Changes the value of the thing the [encoder](../configuration/strip/encoders.md) edits at that moment (wrapping around), and shows that value. |
| Encoder pushed | The next thing the encoder edits: the position of the ring (`ring 7`), its mode with and without the two LEDs at the ends of the ring (`dot`, `boost`, `wrap`, `spread`, `dot+c` ...), the color of the LCD, the motor fader in steps of 10 % (`fad 60%`). |

The top line of the LCD names the strip, the bottom line shows the last input for 2 seconds, then what the encoder
edits. The command prints every input with the answer. `--no-events` ends after the sweep.

While the daemon runs, it has the control surface, so `test` asks the daemon to run the test (the GUI's "Test the device"
does the same). The slots show on the control surface again when the test ends, and the log of the daemon shows the inputs
(`journalctl --user -u xtouch-daemon -f`). The test then runs until Ctrl+C: `--no-events` fails while the daemon
runs.

Without a daemon, `test` opens the control surface itself, found by the `name` in `[device]`. `--virtual-device` (or
`[device] virtual = true`) tests the [virtual device](#virtual-device) instead, which has to run already, in another
terminal.

## `virtual-device`

```shell
xtouch-daemon virtual-device [--broken-touch 1,4] [--log-level debug]
```

A virtual X-Touch Extender, for trying the daemon without a physical control surface (see
[Without a physical control surface](../getting-started/without-a-device.md)): `xtouch-daemon run --virtual-device` drives it instead
of the real one. It runs headless until interrupted (Ctrl+C); the GUI can host one itself. One daemon at a time can
use it.

| Option | Meaning |
|---|---|
| `--broken-touch` | The faders whose touch sensor failed, counted from 1 on the left, e.g. `1,4`: they never report a touch, see [Motor faders](hardware.md#motor-faders). |
| `--log-level` | `debug` also logs every message of the daemon. |

## `status`

```shell
xtouch-daemon status [--json]
```

Asks the running daemon what each strip of the control surface shows now: what the slot of the strip shows (a
channel, or what a pool gave it), the two lines of the LCD, its color, the fader, the meter, the ring, the LEDs that
are lit and what each control does. Above the strips it prints the connections, the mode and the states that are on:

```
$ xtouch-daemon status
Daemon 0.3.0: control surface connected, sound server connected, MQTT connected
Configuration: /home/me/.config/xtouch-daemon/config.toml: running
Mode: default (picked by the rules)
States on: call (mumble runs)
Strip 1: out
    'Phones' / '46%', cyan, fader 46 %, meter 9/14, ring 4/11, LEDs: select
    fader: The volume of Phones.
    mute: Mutes Phones; again unmutes it.
Strip 2: people:Alice
...
```

The line `Configuration` compares the file with what the daemon runs:

- `running`: the daemon runs the file as it is now.
- `changed, not loaded yet`: the file changed after the daemon loaded it. The daemon loads it a moment later by
  itself, or now with [`reload`](#reload).
- `has errors, the daemon runs the configuration before`: the daemon loaded the file and didn't take it. The errors
  follow, indented.
- `has errors, the daemon runs the last good configuration`: the daemon started with a file that has errors, see
  [A file with errors at the start](../configuration/index.md#a-file-with-errors-at-the-start).

The fader is in percent of its way up; the meter goes up to 14 and the ring to 11, as on the
[X-Touch Extender](hardware.md). When the GUI runs the test, shows a situation of Simulate or previews a
configuration, a line says so: the strips show that, not the slots of the file. While the control surface
[sleeps](#sleep), a line says so too, and the strips show dark. It needs the running daemon.

A pool can have more members than slots. Then the last line names those that have no strip, e.g.
`No strip for: mpv (pool apps: its slots show others, or no slot names it)`. Nothing is wrong: each one comes onto
a slot of the pool when one is free. An application or a person has no strip either while no slot names `auto` or its
pool; the outputs and inputs of `devices` are left out then.

## `mode`

```shell
xtouch-daemon mode [NAME | auto | --next | --previous]
```

Without arguments it prints the [modes](../configuration/slots.md#states-and-modes) of the running daemon, marks the
one that is on, and says whether it was picked by hand. `mode gaming` picks the mode `gaming`, `--next` and
`--previous` the one after or before it, and `auto` (no mode name) lets the rules decide again. It needs the running
daemon. How long a pick lasts: [States and modes](../configuration/slots.md#states-and-modes).

## `sleep`

```shell
xtouch-daemon sleep [on | off | toggle] [--json]
```

`sleep on` puts the control surface to [sleep](../configuration/behavior.md#sleep): the LCDs, their backlight, the
LEDs, the rings and the meters go off, and the faders stay where they are. `sleep off` wakes it, and `sleep toggle`
does whichever of the two it isn't. Each prints what holds afterwards, `Sleep: on` or `Sleep: off`. Without an
argument it only prints that. The switch `switch.<ns>_sleep` of [Home Assistant](../guides/home-assistant.md#the-control-surface)
follows each change.

Exit codes: 4 if no daemon runs (or it did not answer), 5 if the daemon is older than the command.

## `channel`

```shell
xtouch-daemon channel [CHANNEL]
xtouch-daemon channel CHANNEL [--format TEMPLATE] [--watch]
xtouch-daemon channel CHANNEL choose CHOICE | --next | --previous | --toggle A,B [--only A,B] [--wait]
xtouch-daemon channel CHANNEL volume N | +N | -N
xtouch-daemon channel CHANNEL mute [on | off | toggle]
xtouch-daemon channel CHANNEL loudness [on | off | toggle]
xtouch-daemon channel CHANNEL loudness-profile music | movies | speech | night | --next
```

Tells the running daemon what to do with a channel, for a click in a bar, a hotkey or a script. `ch` is short for
`channel`. Without a channel it lists the channels with the choice each one shows, its volume (`muted` after it while
it is muted) and its even loudness. A channel without a volume, or one that is idle (no application plays), shows
none:

```
$ xtouch-daemon channel
main_output  Speaker  50%
mic                   80% muted
browser               40%        loudness music
lamp
```

With a channel it shows its volume, whether it is muted, its output or input, its even loudness, the
[boost](../configuration/behavior.md#boost) of its output or input and its `choices`: `*` marks the choice it shows, `-` one that
is not there (Bluetooth headphones that are off):

```
$ xtouch-daemon channel main_output
Volume: 50%
Muted: no
Device: alsa_output.pci-0000_11_00.4.iec958-stereo
  Phones
* Speaker
- Buds
```

`--format` prints one line with the fields of the channel that you pick, e.g. for a status bar:

```
$ xtouch-daemon channel main_output --format '{label} {volume}%'
Speaker 50%
```

The fields are the keys of `--json`, in braces. A field that has no value, e.g. the volume of an idle channel, is
empty. A few fields are written for a bar:

| Field | What it holds |
|---|---|
| `{label}` | The top line of the channel's LCD: the choice of an output, the name of an application. |
| `{long_label}` | The [long label](../configuration/channels/index.md#long-labels) that goes with `{label}`, e.g. `Speakers`; `{label}` where there is none. |
| `{name}` | The name of the channel in the configuration: its `label`, else its id. |
| `{choice}` | The choice the channel shows, e.g. `Speaker`. Empty while none of its choices is there. |
| `{volume}` | The volume, in percent, without the `%`. |
| `{muted}` | `muted` while the channel is muted, else empty. |
| `{level}` | The volume with `%`, and `muted` after it while muted, e.g. `50% muted`. |
| `{boost}` | The [boost](../configuration/behavior.md#boost) of its output or input, e.g. `+6 dB`. Empty without one. |
| `{loudness_profile}` | The profile of its [even loudness](../configuration/channels/applications.md#even-loudness), e.g. `music`. |
| `{value_text}` | The value of a `custom` channel as its `format` writes it, e.g. `72%`. |

Python's format specs work too: `{volume:>3}` pads the volume to 3 places. A field that doesn't exist fails with exit
code 2 and lists the fields.

`--watch` keeps running: it prints the line once, and again each time it changes. Without `--format` it prints
`{long_label} {level}`, e.g. `Speakers 50%`. With `--json` it prints the channel as one line of JSON per change. While no
daemon runs, or the configuration has no such channel, it prints an empty line (`null` with `--json`), and it tries
again every 2 seconds, so a restart of the daemon needs no restart of the bar. It ends with Ctrl+C or when the bar
closes its output. The guide [Status bar](../guides/status-bar.md) shows a whole polybar module.

`choose` switches the channel to another choice, the same way Select on its strip does: the card switches its
profile first if the choice needs one, the media of browsers don't pause, and the strip and Home Assistant show the
new choice. It works while the channel is on no strip, too. A choice is named by its label (upper or lower case), or by
`#N`, its place in the list from 1. The label of a choice with a wildcard
([several devices of one pattern](../configuration/channels/devices.md#several-devices-of-one-pattern)) stands for
all of its outputs: `choose Buds` picks the one of them that was the default last, and `--toggle Phones,Buds` steps
through Phones and all of them.

- `choose Speaker` switches to Speaker.
- `--next` and `--previous` switch to the next or previous choice that is there, in the order of `choices`.
- `--only A,B` with `--next` or `--previous` steps through those choices only. From another choice, it goes back to
  the one of them that was chosen last.
- `--toggle A,B` is short for `--next --only A,B`.
- `--wait` returns once the switch is done, at most 15 seconds later. Without it, `choose` returns when the switch
  starts.

In a [polybar](https://github.com/polybar/polybar) module, a left click switches between your headphones and a right
click picks the speakers (the whole module is in [Status bar](../guides/status-bar.md)):

```ini
click-left = xtouch-daemon channel main_output choose --toggle Phones,Buds
click-right = xtouch-daemon channel main_output choose Speaker
```

The other commands change the channel as its strip would, also while the channel is on no strip:

- `volume 40` sets the volume to 40 %, `volume +5` raises it by 5 points, and `volume -5` lowers it. The volume stays
  within the range of the fader (`min_volume`, `max_volume`), and the fader moves there as for the encoder.
- `mute on` mutes the channel, `mute off` unmutes it, and `mute` alone toggles it, as Mute does.
- `loudness on`, `loudness off` and `loudness` alone switch the
  [even loudness](../configuration/channels/applications.md#even-loudness) of an `apps` channel, as a button with
  `loudness` does. The LCD names the profile when it goes on.
- `loudness-profile movies` gives the even loudness that profile, and `loudness-profile --next` the next one of the
  channel's `loudness_profiles`, as a button with `loudness_profile` does. The LCD names the new profile.

`volume` and `mute` fail while the channel is idle (an `apps` channel whose applications don't play, an output that
is not there). `loudness` and `loudness-profile` fail for a channel without even loudness. Each command prints one
line, e.g. `browser: 45%`, and the data of the reply with `--json`, e.g. `{"channel": "browser", "volume": 45}`.

The exit code tells a script what went wrong: 1 the daemon refused (no such channel or choice, the choice is not
there, the channel is idle or has no such setting), 2 wrong arguments, 3 none of the choices of `--only` is there, 4
no daemon runs, 5 the daemon is older than the command and needs a restart.

## `why`

```shell
xtouch-daemon why SLOT | CHANNEL
```

Asks the running daemon why a slot (its number, 1 for the leftmost one) shows what it shows. It says which candidate
of the slot wins and why each candidate before it (higher in the entry of the slot) does not. For a channel (its id)
it tells on which slots the channel is and why it is not on the others that offer it:

```
$ xtouch-daemon why 2
Slot 2: voip if call: doesn't hold (call is off); shows auto:app:firefox
$ xtouch-daemon why browser
browser: on slot 4; not slot 8 (on slot 4 (tie, to the left))
$ xtouch-daemon why 3
Slot 3: shows chat; chat stays: window Telegram; leaves in 12 s; then shows auto:app:spotify
```

In the first example, `voip if call` does not hold because the state `call` is off, so slot 2 shows the next
candidate: `auto`, which gave it the application Firefox (`auto:app:firefox`). In the second, slots 4 and 8 offer the
channel `browser`, but a channel takes one strip only. The daemon ranks the channel in each slot (how high it is in
the list of that slot); equal ranks are a "tie", and the left slot wins. (The examples come from different
configurations.)

The last example shows what holds the slot and which timer runs. The channel `chat` stays while you can see a window
of Telegram (`keep_while_visible`), and its `absent_after` runs for another 12 seconds. `then shows` says what the slot
shows once the channel is gone. A channel or an application can be held by:

- an application that plays or is paused,
- a window you can see,
- a person in the voice chat,
- an output or input that is there,
- a state that the candidate of the slot asks for,
- "stopped, and stays a while": the `hold` of a pool, or the `absent_after` of a channel.

A timer that brings a channel (`present_after`) reads "comes in 3 s". `why chat` tells the same for a channel. A slot of
a pool tells it for its application, person or sound device.

The GUI shows the same above the inspector of a slot on the page Slots.

## JSON output

With `--json`, a command prints one JSON object instead of its text. The keys:

| Command | Keys |
|---|---|
| `check-config` | `file` (`null` without a file), `valid`, `channels` (per channel its `type`, `description` and `targets`), `outcomes` (every combination, also without `--all`: its `label`, `mode`, the states `on`, the `flipped` channels and pools, and what the `slots` show), `notes`. With `--diff`: `diff` with the file it compares `against`, the `channels` `added`, `removed` and `changed`, with the `options` that changed per channel, and the `outcomes` that changed (each with `label`, `mode`, `on`, `flipped`, what the slots showed `before` and show `after`, `null` for a situation one of the files doesn't have, and the numbers of the `slots` that changed). With `--live`: `live`, per finding its `kind` (`no_device`, `no_card`, `no_profile`, `no_port`, `device_without_channel`, `app_without_channel`), `message` and `channel` (`null` for an output, input or application without one). A configuration with a mistake prints `valid: false` and the `error`, and exits with 1. |
| `presets` | `presets`: per preset its `preset` (`@music`), `description`, `streams` and `processes` (`null` where it can't be used) and `note`. |
| `reload` | `file`, `running` (whether the daemon runs the file now), `loaded` (whether it loaded it just now) and the `error` (`null` while it runs the file). |
| `list-devices` | `outputs` and `inputs` (each with `name`, `description`, `default`, `volume`, `muted`, `running`, `card`, the `boost` in dB, `null` without one, its `ports` (`name`, `description`, `available`: `null` where the card can't tell) and the name of the active `port`), `cards` (`name`, `description`, the active `profile`, `profiles`). |
| `list-apps` | `apps`: per application its `app`, `alias`, `binary`, `presets`, `volume`, `muted`, `paused` and where it `goes_to`. |
| `status` | `daemon_version`, the connections (`control_surface`, `virtual`, `sound_server`, `mqtt`, `homeassistant`, `voip`; `null` for one the daemon does not have), `showing` (`configuration`, `test`, `simulation` or `preview`), `asleep`, `config` (the `file`, its `state`: `running`, `changed`, `rejected`, `last_good` or `unknown` for an older daemon, and the `error` of a file the daemon didn't take), `mode`, `mode_by_hand`, `states_on` (each state with what turned it on), `waiting`, and `strips`: per strip its `slot` (`channel`, `pool`, `member`), `lcd`, `color`, `leds`, `fader` (0 to 1), `touched`, `meter`, `ring`, `ring_mode` and `controls`. |
| `mode` | `mode`, `by_hand`, `modes`; after a pick only the `mode` picked. |
| `sleep` | `asleep`. |
| `channel` | `channels`: per channel its `id`, `choices`, those `available`, the `choice` it shows and whether a switch to it is on its way (`choosing`), its `kind` (the type in the configuration), `label`, `color`, `volume` and `muted` (`null` while idle), the node names of its output or input (`devices`), the indexes of its playback `streams`, its even loudness (`loudness` on or off and `loudness_profile`, `null` without), the `boost` of its output or input in dB (`null` without), its `name` in the configuration (its `label`, else its id), the node name of the output or input of each choice (`choice_devices`, empty for a choice whose output or input isn't there), the `device` option of each choice in the configuration (`choice_patterns`), the name of the port of each choice (`choice_ports`, empty while no choice has a `port`), and of a custom channel its `value` (between `value_min` and `value_max`, `null` while not known), the value as its `format` writes it (`value_text`), the `level` of its meter (0 to 1, `null` without one) and the `buttons` whose press does something (`name`, `tip`, `led`); with a channel only that channel. After `choose`: the `channel` and the `choice`; after `volume` the `volume`, after `mute` `muted`, after `loudness` `loudness` and `profile`, after `loudness-profile` `profile`. |
| `why` | For a slot: `slot`, `candidate`, `channel`, `pool`, `member` and the lines of `why`. For a channel: `channel`, `where` and `hold`. For a slot, `hold` (`subject`, `present`, `reasons`, `pending`) and `then` come with the rest. |
| `simulate` | `slots` (per slot `slot`, `shows`, `channel`, `pool`, `member`, `why`) and `waiting`; with `--table` the `outcomes`; with `--replay` the `events`, the `summary` and the `flaps`. |

A coding agent can change the configuration with the file alone: it edits the file, checks it with
`check-config --json` (with `--diff` and `--live`), confirms with `reload --json` that the daemon runs it, and reads
what the strips show with `status --json`. [`agent-guide`](#agent-guide) tells an agent all of that.

## `mumble-plugin`

```shell
xtouch-daemon mumble-plugin [--build] [--install]
```

The [Mumble plugin](../guides/mumble.md) that gives the strips of people the people of your Mumble channel. Without
options it tells where the plugin is, whether Mumble is installed, and whether Mumble has the plugin:

```
Plugin: /usr/share/xtouch-daemon/xtouch-daemon.mumble_plugin
Mumble: installed
In Mumble: /home/me/.local/share/Mumble/Mumble/Plugins/libxtouch-daemon.so
```

| Option | Meaning |
|---|---|
| `--install` | Copies the plugin into Mumble's plugin directory (native, else the Flatpak's), replacing an older one; then Mumble needs "Reload plugins". Without a plugin it builds one first. |
| `--build` | Builds the plugin from `integrations/mumble` in a git clone of the project (needs `cmake` and a C compiler) into `integrations/mumble/build/`. With `--install`: builds it again first. |

A release has the plugin built in `/usr/share/xtouch-daemon/`; a git clone builds it, and takes its own build first.

## `teamspeak-plugin`

```shell
xtouch-daemon teamspeak-plugin [--build] [--install]
```

The [TeamSpeak plugin](../guides/teamspeak.md) that gives the strips of people the people of your TeamSpeak channel.
Without options it tells where the plugin is, whether TeamSpeak 3 is installed, and whether TeamSpeak has the plugin:

```
Plugin: /usr/share/xtouch-daemon/xtouch-daemon_linux_amd64.so
TeamSpeak: installed
In TeamSpeak: /home/me/.ts3client/plugins/xtouch-daemon_linux_amd64.so
```

| Option | Meaning |
|---|---|
| `--install` | Copies the plugin into `~/.ts3client/plugins`, replacing an older one; then TeamSpeak needs "Reload All" (Tools, Options, Addons) or a restart. Without a plugin it builds one first. |
| `--build` | Builds the plugin from `integrations/teamspeak` in a git clone of the project (needs `cmake` and a C compiler) into `integrations/teamspeak/build/`. The first build downloads the headers of TeamSpeak's plugin SDK into `integrations/teamspeak/sdk/`. With `--install`: builds it again first. |

A release has the plugin built in `/usr/share/xtouch-daemon/`; a git clone builds it, and takes its own build first.
TeamSpeak counts as installed
with a `teamspeak3` command, `/opt/teamspeak3` or `~/.ts3client`.

## `install-service`

```shell
xtouch-daemon install-service [--now] [--remove-override]
```

Writes the systemd user unit `~/.config/systemd/user/xtouch-daemon.service` for the installed `xtouch-daemon` and
reloads systemd. `--now` also enables and starts it. The unit:

- is `Type=notify` and reloads with `SIGHUP`;
- restarts the daemon on failure, after 2 s, and after a longer wait for each failure in a row, up to 60 s
  (`RestartSteps=5`, `RestartMaxDelaySec=60`, from systemd 254 on; an older systemd ignores them with a warning);
- watches the daemon: it tells systemd every second that its event loop runs. After 30 s without that (`WatchdogSec=30`)
  systemd ends it with `SIGABRT` and starts it again. The stacks of the daemon's threads go to the log, so the log shows
  where it hung;
- gives the shutdown sequence 30 s (`TimeoutStopSec=30`), then ends the daemon with `SIGKILL`.

A unit written by an older version lacks the watchdog and the longer waits: run `install-service` again.

The [Arch Linux package](../getting-started/install.md#arch-linux) installs its unit as
`/usr/lib/systemd/user/xtouch-daemon.service`. There `install-service` writes no file: it reloads systemd, and with
`--now` enables and starts that unit. A unit in `~/.config/systemd/user` (e.g. written before by a git clone)
overrides the one of the package; the command says so.

| Option | Meaning |
|---|---|
| `--now` | Also enable and start the service. |
| `--remove-override` | Only remove `~/.config/systemd/user/xtouch-daemon.service`, so the unit of the package is in effect. An enabled service stays enabled, and a running one restarts with the program of the package. |

Logs: `journalctl --user -u xtouch-daemon -f`.

## `gui`

```shell
xtouch-daemon gui [-c FILE]
```

Edits the configuration in a window, and applies it. It needs the optional part `gui` of the package, or on Arch
Linux the package `xtouch-daemon-gui-bin` (command `xtouch-daemon-gui`); see [Install](../getting-started/install.md)
and [GUI](../guides/gui.md).

From the start until the window shows, a splash screen shows the name and the version in the middle of the monitor under
the mouse. Its eight strips play the [startup sequence `show`](../configuration/behavior.md) (with the defaults, about
1.2 s), and it stays at least until that is over. Meanwhile, the line of colors under the name turns. It opens from a
line across its middle and closes back to one, in 0.15 s each. The splash screen is a small window of its own in Tk, so
it shows before Qt is loaded, which can take several seconds on the first start after an install. Without Tk (Python's
`tkinter`) or without an X display, the GUI starts without it. On Wayland, Xwayland provides the X display.

A step of the start that takes longer than 1 s shows under the version until it is done, e.g. "Reading the sound
server" or "Asking systemd about the service".

The GUI logs to its standard error how long its start took, in parts, and names each step that took 1 s or longer,
for example:

```text
INFO xtouch_daemon.gui.splash: The start was slow: Asking systemd about the service took 1.84 s
INFO xtouch_daemon.gui.quick.app: The window showed after 0.98 s: Python and the command line 0.30 s, the splash screen 0.00 s, the modules of the GUI 0.14 s, Qt and the backends 0.09 s, the QML of the window 0.31 s, the first frame 0.13 s
```

Started from a launcher of the desktop, the standard error of the GUI usually goes to `~/.xsession-errors` or to the
journal (`journalctl --user`).

Qt keeps the QML of the window it compiled in the runtime directory (`$XDG_RUNTIME_DIR/xtouch-daemon-gui/qmlcache`, in
memory), not in `~/.cache`: after an upgrade it writes all of it again, which took 7 to 16 s on ZFS. Each boot starts
with an empty cache, which costs the first start less than 0.1 s. `QML_DISK_CACHE_PATH` sets another place.

## `mixer`

```shell
xtouch-daemon mixer
xtouch-mixer
```

Shows the [mixer](../guides/mixer.md): the volumes of the applications, outputs and inputs, and the channels of the
running daemon. It needs the same optional part `gui` as `gui`; `xtouch-mixer` is the same command on its own (the Arch
package `xtouch-daemon-gui-bin` has it, with the desktop entry "X-Touch Extender Mixer").

It has its own connection to the sound server (it is the client `xtouch-mixer` there), so it works without a daemon.
While a daemon runs, it reads its live view and asks it to switch choices, even loudness and the volume and Mute of a
channel, as `channel` does; it tries to reach a daemon every 3 s. Its meters are passive captures with `pw-record` of
the strips in view, 20 readings a second, which stop 0.3 s after a strip scrolls out of view. It keeps what it shows
(sections, compact, on top, meters, the size of each layout) in `~/.config/xtouch-daemon/xtouch-mixer.conf`, and takes
the theme of the GUI.

## `simulate`

```shell
xtouch-daemon simulate FILE [--mode NAME] [--state NAME]... [--absent CHANNEL]... [--playing APP]... [--person NAME]... [--table | --replay LOG]
```

Shows what the 8 slots of FILE show in the situation you give, and why not the candidates before the one shown (see
[Channels, states and slots](../configuration/slots.md)).

| Option | Meaning |
|---|---|
| `--mode`, `--state` | The mode and the states that are on; the others are off. |
| `--absent` | A channel that is not present; the others are. |
| `--playing`, `--person` | The applications that play (in the order they started) and the people in the voice chat, for the pools `auto` and `people`. |
| `--table` | Instead of one situation, a table like that of `check-config`: a row for each combination of states and absent channels that changes what the slots show. |
| `--replay LOG` | Instead: replays observations recorded by `observe` through FILE. Prints when states and slots changed, how often each slot changed, the flaps (a slot back to what it showed within 60 s) and how long each state was on. |

## `observe`

```shell
xtouch-daemon observe LOG [--interval 2.0] [--process NAME]...
```

Records, every `--interval` seconds, what plays and records on the sound server, the outputs and inputs, the running
processes (those of the presets, and `--process`) and the voice chat of the running daemon, and appends a line of JSON
to LOG when that changed. The field `absent` lists the channels that are not there now (for a
[`custom` channel](../configuration/channels/custom.md), its option `present` says when it is). It runs until Ctrl+C.
`simulate FILE --replay LOG` replays the log.
