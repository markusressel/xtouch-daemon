# General settings

Six sections that you only need when the defaults do not fit:

- `[device]` is about the control surface itself.
- `[faders]` sets how fast the motors move the faders.
- `[behavior]` sets the volume scale of the faders, the steps of the encoders and the meters of all strips, and which
  streams count as applications.
- `[aliases]` sets the names that application strips show.
- `[boost]` makes quiet outputs and inputs louder, e.g. speakers that are quieter than your headphones.
- `[metrics]` serves numbers about the daemon to Prometheus, e.g. for a dashboard in Grafana.

The [GUI](../guides/gui.md) has them on the page Settings.

## `[device]`

| Option | Default | Meaning |
|---|---|---|
| `name` | `"X-Touch-Ext"` | Part of the name of the sound card of the control surface, as `/proc/asound/cards` lists it. The daemon takes the first card whose id or description contains this text, with the same upper and lower case. In the card line `0 [XTouchExt      ]: USB-Audio - X-Touch-Ext`, the id is `XTouchExt` and the description is `USB-Audio - X-Touch-Ext`. The default fits the X-Touch Extender, so you rarely change it. |
| `virtual` | `false` | Drive the [virtual device](../getting-started/without-a-device.md) (the control surface drawn in the GUI) instead of the physical control surface (`xtouch-daemon run --virtual-device` does the same for one run). |
| `touch_required` | `true` | Whether a fader changes a value only while the control surface reports a touch. `false` makes every move count, see [below](#faders-without-a-touch-sensor). |
| `auto_touchless` | `true` | Whether the daemon finds faders whose touch sensor fails by itself and treats them like `touchless_faders`, see [below](#faders-without-a-touch-sensor). |
| `touchless_faders` | `[]` | Faders whose touch sensor does not work, numbered from 1 on the left, see [below](#faders-without-a-touch-sensor). |
| `touch_faders` | `[]` | Faders whose touch sensor works, numbered from 1 on the left: their touches always count, see [below](#faders-without-a-touch-sensor). |
| `lcd_top` | `"center"` | Where the top line of each LCD puts its text, the label of the strip: `"center"` in the middle, `"left"` at the left edge. |
| `lcd_bottom` | `"left"` | Where the bottom line puts its text, e.g. the volume: `"left"` or `"center"`. |
| `startup` | `"sweep"` | How the strips light up after a connect, see [below](#startup-and-shutdown-sequences). |
| `shutdown` | `"sweep"` | How the strips go dark when the daemon stops, see [below](#startup-and-shutdown-sequences). |
| `startup_sweep_delay`, `shutdown_sweep_delay` | `80` | Milliseconds from one strip to the next in `sweep`, see [below](#the-pace-of-a-sequence). |
| `startup_curtain_delay`, `shutdown_curtain_delay` | `80` | Milliseconds from one pair of strips to the next in `curtain`. |
| `startup_show_delay`, `shutdown_show_delay` | `60` | Milliseconds from one strip to the next in `show`: the speed of the wave. |
| `startup_show_step`, `shutdown_show_step` | `30` | Milliseconds per step of the light of a strip in `show`, from 10 to 200. |
| `startup_show_fader`, `shutdown_show_fader` | `60` | The height, in percent, that the faders rise to in `show`. |
| `sleep_wake` | `"strip"` | What a touch does while the control surface sleeps: `"strip"`, `"all"` or `"none"`, see [below](#sleep). |
| `sleep_peek` | `5` | Seconds a strip that a touch woke stays lit after your last touch, from 1 to 60. |

A reload takes every option of `[device]`: with another `name` or `virtual`, the daemon connects to the other control surface without a restart, and the strips show the same on it.

### Startup and shutdown sequences

When the daemon connects to the control surface, the strips light up and their faders come up to their values; when
the daemon stops, the strips go dark and their faders go down. `startup` and `shutdown` choose how. If the control
surface comes back while the daemon runs (e.g. after you pulled its USB cable), the strips show everything at once,
without the startup sequence.

| Value | Startup | Shutdown |
|---|---|---|
| `instant` | All strips at once. | All strips at once. |
| `sweep` | One after the other from the left. | One after the other from the right. |
| `curtain` | From the middle outwards, pair by pair (4 and 5 first, 1 and 8 last). | From the outside in. |
| `show` | One wave of light runs across the strips from the left, in about 1 second at the default pace. As it passes a strip, the strip lights up fully and its fader rises. Then the light goes off, the fader falls to its value and the strip shows its content. | The same wave, from the right. Behind it, the strips are dark and their faders at the bottom. |

```toml
[device]
startup = "show"
shutdown = "curtain"
```

The GUI plays the sequence you pick on its page Settings → Extender, with the pace you set, so you can try them
without restarting the daemon.

#### The pace of a sequence

Each sequence has options for its pace, separately for the startup and the shutdown. Their names start with the
direction and the sequence, e.g. `startup_sweep_delay` for the `sweep` at startup. An option of a sequence you don't
use changes nothing, and the GUI shows only the options of the chosen sequence.

- `sweep` and `curtain` have a delay: the milliseconds from one strip, or one pair of strips, to the next.
- `show` has a delay too, the milliseconds from one strip to the next. `step` is the milliseconds per step of the
  light of one strip: its ring lights one more LED and its meter one more level. The light takes 24 steps, 12 up and
  12 down, so with the default of 30 ms one strip takes about 0.7 seconds. `fader` is how high the faders rise, in
  percent; a fader whose value is higher stays at its value.
- `instant` has none.

```toml
[device]
startup = "sweep"
startup_sweep_delay = 40      # a faster sweep from the left
shutdown = "show"
shutdown_show_delay = 120     # a slow wave from the right
shutdown_show_fader = 100     # the faders go all the way up first
```

### Sleep

When you leave your desk, you can put the control surface to sleep: its LCDs, their backlight, the LEDs, the rings of
the encoders and the meters go off. The faders stay where they are and go on following the volumes, so nothing has to
move when the control surface wakes up again. While it sleeps, the meters stop reading the audio.

Sleep is not an option of the file: you turn it on and off while the daemon runs, in one of these ways:

- In Home Assistant, with the switch `switch.<ns>_sleep`, e.g. from an automation that runs when you leave the room
  (see [Home Assistant](../guides/home-assistant.md#the-control-surface)).
- With the command `xtouch-daemon sleep on` and `xtouch-daemon sleep off` (see
  [Commands](../reference/commands.md#sleep)), e.g. from a keyboard shortcut.
- With the button Sleep above the drawing in the [GUI](../guides/gui.md#sleep).

`sleep_wake` sets what happens when you touch the control surface while it sleeps:

| Value | What a touch does |
|---|---|
| `strip` | The strip you touch lights up, and goes dark again `sleep_peek` seconds after your last touch. |
| `all` | All strips light up, and sleep ends. |
| `none` | Nothing lights up. The controls work in the dark. |

With `strip` and `all`, the press of a button or of the encoder, or the turn of the encoder, that wakes a strip does
nothing else: you can't see what you press in the dark. A fader works at once, because it moves under your hand
anyway. A strip stays lit while your finger is on its fader.

```toml
[device]
sleep_wake = "strip"   # a touch lights up that strip
sleep_peek = 10        # for 10 seconds after the last touch
```

### Faders without a touch sensor

The daemon changes a value only while you touch the fader (see [Hardware](../reference/hardware.md#motor-faders)),
because the motor also moves the faders. A touch sensor can fail in two ways:

- It misses your touch. The daemon never sees a touch, so the motor moves the fader back to its value shortly after
  every move you make.
- It sticks on. The control surface itself holds the motor of a touched fader still, so the fader stops following
  the value: when the volume changes somewhere else, the fader stays where it is. Nothing the daemon sends moves it
  until the sensor lets go; switching the control surface off and on makes it let go.

A fader without a working sensor works without it: a move counts as a touch, and half a second without a move counts
as letting go. The touch its sensor reports counts for nothing, so your moves still change the value while the
sensor sticks on, and a release it reports still lets go at once. The motor of a fader whose sensor sticks on stays
still all the same: the daemon logs a warning, and the window "Device" of the [GUI](../guides/gui.md) says which
fader it is until the sensor lets go or you hide the message. When you let go within 2 % of the fader's value, the fader stays where you
left it. Its motor still pushes while it moves the fader, because nothing tells the control surface about your hand.

You don't need to find the broken faders yourself. With `auto_touchless` (on by default), the daemon watches what
each touch sensor reports. A sensor that misses touches of your hand, or keeps reporting a touch for a long time
without a move, makes its fader work without the sensor. The daemon keeps watching, so a sensor that works again
counts again after a few touches. One odd touch decides nothing, so a working sensor keeps its trust when your
finger rests on a fader for once. The log of the daemon says each time it marks a fader, or trusts it again, and
why. The daemon remembers this across restarts. [Hardware](../reference/hardware.md#motor-faders) says exactly what
counts.

Two lists override what the daemon finds. Count the faders from 1 on the left:

- `touchless_faders` lists faders whose sensor is broken: they always work without it.
- `touch_faders` lists faders whose sensor works: their touches always count.

A fader can't be in both. The GUI has toggles for them under Settings, Extender.

```toml
[device]
auto_touchless = true    # the daemon finds the other broken sensors
touchless_faders = [1]   # the touch sensor of fader 1 is broken
touch_faders = [8]       # the touch sensor of fader 8 works, whatever the daemon finds
```

With `auto_touchless = false`, the GUI shows a warning above the virtual device when you move a fader 3 times in a
row and the motor moves it back each time. Its button **Use without touch** adds that fader to `touchless_faders`
and saves the file.

`touch_required = false` does the same for all faders, with the limits below. Use it also if a working sensor does
not notice your finger, e.g. when you push the fader from below.

```toml
[device]
touch_required = false   # every move of a fader counts
```

What it can't do:

- **Resting fingers:** a finger that rests on the fader without moving it counts as gone after half a second. If the
  value changed somewhere else in the meantime (e.g. in the volume control of the desktop), the fader moves out
  from under your finger.
- **The first 3 seconds after a connect:** the X-Touch Extender moves all its faders down by itself, so in these 3 seconds a
  fader counts a move only with a real touch.

## `[faders]`

How the motors move the faders. A motor fader doesn't jump to a new volume: it glides there, like a weight on a
spring that slows down before it arrives and never overshoots. A volume that changes in small steps, e.g. when you
drag the volume of your headphones in the desktop, becomes one even movement.

```toml
[faders]
glide = 100        # milliseconds to a new volume, about
slow_glide = 300   # milliseconds to the bottom, about, and to its place after a connect
ease_in = 50       # milliseconds to come up to speed when a fader starts or turns around
bottom_clearance = 2   # percent of the travel at the bottom the faders keep clear of
top_clearance = 2      # and at the top
```

| Option | Default | What it does |
|---|---|---|
| `glide` | `100` | Milliseconds, about, a fader takes to glide to a new volume: 20 to 2000. Shorter follows a change more closely; longer moves more calmly. |
| `slow_glide` | `300` | Milliseconds, about, of the big moves, 20 to 2000: a fader goes to the bottom when its strip has nothing left to control or the daemon stops, and to its place after the X-Touch Extender connects. |
| `ease_in` | `50` | Milliseconds a fader takes to come up to speed when it starts or turns around, 0 to 500. Longer starts more softly and quietly, but the fader then moves faster in the middle. `0` starts at full force. |
| `bottom_clearance` | `2` | Percent of the travel at the bottom that the faders keep clear of, 0 to 10. A fader at volume 0 rests this far above the bottom, so its motor doesn't knock against the end stop when it starts. A fader you pull below it reads 0 and stays there. `0` uses the whole travel. |
| `top_clearance` | `2` | Percent of the travel at the top that the faders keep clear of, 0 to 10. A fader at the top of its scale stops this far below the end stop, which its motor can't quite reach: it would push against it, and against your hand. A fader you push above it reads the top and stays there. `0` uses the whole travel. |

The big moves are slower for a reason: after a fast move to the bottom, a motor may stop a little short of it.
Below about 200 for `slow_glide`, a fader may stay a few millimeters above the bottom. The startup and shutdown
sequence `show` moves the faders at its own pace (`startup_show_step`).

The GUI's virtual device glides with the same times. A change applies when the daemon loads the file again.
[Fader motion](../reference/hardware.md#fader-motion) explains how the faders move, and why.

## `[behavior]`

| Option | Default | Meaning |
|---|---|---|
| `max_volume` | `130` | The volume of a fader at the top, 100..200 percent. Above 100 % the audio is amplified in software. See [the volume scale](#the-volume-scale). Channels may have their own [range](channels/index.md#volume-range). |
| `unity_at` | `77` | Where on the fader 100 % is, 10..95 percent of the travel from the bottom. The scale printed next to the faders of the X-Touch Extender marks 0 dB at about 77. See [the volume scale](#the-volume-scale). |
| `encoder_step` | `1` | Percent per encoder step, 1..10. Used by the `volume` and `homeassistant` [encoders](strip/encoders.md), and as the default `step` of a [value of your own](channels/custom.md#a-value). |
| `reset_volume` | `100` | The volume a push on a `volume` encoder sets, 0..200. A value above `max_volume` is an error that `xtouch-daemon check-config` reports. If a channel has its own range, the push sets the nearest volume inside that range. |
| `new_app_volume` | not set | The volume, in percent (0..100), that an application gets the first time it plays. Not set, the daemon leaves it to WirePlumber, which plays a new application at 100 %. See [below](#the-volume-of-new-applications). |
| `meters` | `true` | Whether the LED meters show audio levels at all. The `meter` option of a channel turns off a single one. |
| `meter_smoothing` | `"dips"` | How the meters keep from flickering with music: `"dips"`, `"fall"` or `"off"`. See [Meter smoothing](#meter-smoothing). |
| `meter_fall` | `20` | Decibels a second a meter falls with `meter_smoothing = "fall"`, 5..200. One LED is 5 dB. |
| `meter_dip_hold` | `50` | Milliseconds a dip by one LED has to last before the meter shows it, with `meter_smoothing = "dips"`, 0..500. |
| `meter_latency` | `true` | Whether the meters wait until you hear the sound: on Bluetooth headphones, about a quarter of a second. `false` shows the level as the application plays it. See [Meters](channels/index.md#meters). |
| `mute_led` | `"on"` | The [LED](strip/leds.md) of Mute while a strip is muted: `"on"` lights it, `"flash"` makes it flash, so nothing muted goes unnoticed. A channel, a pool or the entry of one slot may have its own `mute_led`. |
| `follow_focus` | `true` | The window you switch to brings its application onto a strip, if it plays but waits in its pool without one. See [below](#the-window-in-focus). |
| `hide_streams` | `"filters"` | The streams that don't count as applications, so no strip and no row of the mixer shows them: `"filters"` leaves out the output of filter chains, `"virtual"` also that of loopbacks and other virtual devices, `"none"` leaves out nothing. See [below](#streams-that-are-not-applications). |
| `meter_point` | `"pre_fader"` | Where the meters take the level: `"pre_fader"` before the volume of each strip, so the meter shows what the application plays, even when you turned it down (but not to 0); a muted application or input goes dark, see [Meters](channels/index.md#meters). `"post_fader"` after them, so the meter shows what you hear. A channel, or the entry of one slot in `[slots]`, may have its own, see [Meters](channels/index.md#meters). |

`hold` and `exclude` of the strips of applications are in [`[pool.apps]`](channels/applications.md#apps-and-auto).

### Meter smoothing

The meters show the level 40 times a second, and each level is the loudest moment of the last 25 ms. The level of
music jumps up and down by an LED all the time, so a meter that shows every level flickers. `meter_smoothing` picks
how the meters calm it, for all strips:

```toml
[behavior]
meter_smoothing = "fall"     # rise at once, fall slowly
meter_fall = 30              # 30 dB a second: 6 LEDs
```

| `meter_smoothing` | What the meter does |
|---|---|
| `"dips"` (the default) | It rises and falls at once. Only a dip by a single LED waits until it lasts `meter_dip_hold` milliseconds (50 by default). A beat and a pause in the music show at once, and the flicker is gone. A longer hold is calmer; a shorter one follows the music more closely. |
| `"fall"` | It rises at once and falls by `meter_fall` decibels a second, like the meters of most audio programs. It looks calm, but at a slow fall it lags behind a pause in the music. |
| `"off"` | It shows every level as it comes. It reacts fastest, and flickers. |

When the sound stops, the control surface lets every meter fall by itself, whatever `meter_smoothing` says.

### The window in focus

A [pool](slots.md#pools-of-applications-and-of-people) of applications hands out more applications than it has [slots](slots.md): those that find no slot wait. With
`follow_focus`, the window you switch to brings its application onto a slot. Say slot 3 shows the pool `games` and
two games run: the first one has the strip, and the other one waits. Click into the window of the other game, and slot 3
shows it.

- It works for slots of `apps`, `auto` and your own pools of applications. A channel keeps its slot.
- The application must play: the daemon finds it by the process of the window, or one of its child processes (a
  browser plays from one).
- Of several slots of the pool, it takes the one whose application had the focus longest ago. A slot you pinned with
  the [`pick`](strip/encoders.md#pick) encoder keeps its application.
- It needs X11: the daemon reads the window in focus from the window manager. On Wayland it does nothing.

```toml
[behavior]
follow_focus = false   # the strips stay as they are when you switch windows
```

```toml
[behavior]
max_volume = 150
encoder_step = 2
```

### The volume scale

`max_volume` and `unity_at` together say what volume each point of the fader has. The scale printed next to the faders
marks 0 dB (the volume the application sends, 100 %) at about 77 % of the travel, the default of `unity_at`. From the
bottom to that mark the fader goes linearly from 0 to 100 %, from the mark to the top from 100 % to `max_volume`.

- With the default `max_volume = 130` both parts have the same slope (100 / 130 is about 0.77): the fader is linear
  from 0 to 130 %.
- With a larger `max_volume` (up to 200) the part above the mark is steeper.
- With `max_volume = 100`, 100 % is at the top and `unity_at` is ignored.

Examples and a table are at [100 % at the 0 dB mark](channels/index.md#100-at-the-0-db-mark).

### Streams that are not applications

A filter chain of PipeWire, e.g. an equalizer or a boost for your speakers, is two halves: an output that you pick
(say `speaker_boost`), and a stream that plays what comes out of the filter to your real speakers. That stream has
no application behind it, and its volume must stay at 100 %. With `hide_streams = "filters"`, the daemon doesn't
count it as an application: no pool such as `apps` or `auto` hands it out, no `apps` channel is `present` because of
it, and the mixer shows no row for it. The output `speaker_boost` stays an output, so a choice can still name it in
`device`.

- `"filters"`: leaves out the streams of filter chains (`libpipewire-module-filter-chain`).
- `"virtual"`: also leaves out the streams of other virtual devices: loopbacks (also your own `pw-loopback`), echo
  cancellation, combined outputs.
- `"none"`: every stream is an application.

It works for recording too: the half of a filter chain that records your microphone doesn't count for
`recording` in a state. The streams of the daemon's own [even loudness](channels/applications.md#even-loudness) are
never applications, whatever the setting. The daemon and the mixer apply a change when the daemon loads the file
again.

```toml
[behavior]
hide_streams = "virtual"   # also no strip for a loopback
```

### The volume of new applications

WirePlumber, the part of PipeWire that remembers volumes, saves the volume of each application the first time it
plays, and again whenever you change it. The next time the application plays, it gets that volume back. An
application that plays for the first time has no saved volume yet: WirePlumber plays it at its default, 100 %, and
saves that. A game that you start for the first time can be loud.

`new_app_volume` sets that default:

```toml
[behavior]
new_app_volume = 50   # a game played for the first time starts at 50 %
```

Only applications that never played before start at 50 %. Every application that played once has a saved volume
and keeps it, even if you never changed it. So a new value applies to applications that are new from then on, not to
the ones that played before. The daemon stores the value in WirePlumber's own settings, as `wpctl settings --save
node.stream.default-playback-volume` does. So the value holds while the daemon is stopped too, and removing the
option doesn't bring back 100 %: set `new_app_volume = 100` for that. The daemon applies a change when it loads the
file again.

## `[aliases]`

The name that a strip shows for an application, in place of the name the sound server reports. It applies to strips
that take their application from the pools `apps` and `auto`, and to pools of your own with `kind = "apps"`
([Applications](channels/applications.md#apps-and-auto)). An `apps` channel shows its `label` instead. An alias has
at most 7 ASCII characters, to fit the LCD; `check-config` reports a longer one.

```toml
[aliases]
"WEBRTC VoiceEngine" = "Discord"
"Chromium" = "Browser"
```

The key is the application name the sound server reports, with the same upper and lower case. `xtouch-daemon list-apps`
and the GUI's suggestions show it.

## `[boost]`

Some outputs are much quieter than others at the same volume: your speakers at 100 % may be as loud as your
headphones at 40 %. A boost makes an output or an input louder by a number of decibels (dB), so 100 % is loud enough.
A volume above 100 % (`max_volume`) makes it louder too, but loud parts then clip. A boost has a limiter that keeps
the loud peaks below full scale, so they don't clip. The daemon runs the boost as a filter: a virtual sound device of
its own in front of yours, with the same name.

```toml
[boost.outputs]
"alsa_output.pci-0000_11_00.4.iec958-stereo" = 10   # the speakers: 10 dB louder
"bluez_output.*" = 3                                 # all Bluetooth headphones: 3 dB louder

[boost.inputs]
"Blue Yeti" = 6                                      # a quiet microphone, by its description
```

`[boost.outputs]` has the outputs, `[boost.inputs]` the inputs. Each key names a sound device, each value is the
boost in dB, from 0 to 20:

- A key is the node name of the sound device (`alsa_output....` above) or its description (`Blue Yeti`), as
  `xtouch-daemon list-devices` shows them. `*` stands for any text and `?` for one character, as in `device` of
  [`output` and `input` channels](channels/devices.md).
- If several keys match a sound device, the key with its exact node name wins. Without one, the first key in the
  file wins, and the log has a warning.
- 0 is no boost. It is useful under a wildcard: `"bluez_output.buds" = 0` leaves out the buds from
  `"bluez_output.*" = 3` above.

The sound device keeps its name, its strip and its row in the [mixer](../guides/mixer.md). Its fader and its volume
bar work as before, on the boosted sound. The volume keys of your desktop work too: the virtual sound device of the
boost becomes the default, so they set its volume. Other volume controls, e.g. pavucontrol, show both: the virtual
sound device, and your sound device itself, which stays at 100 %. The daemon sets it back there when you change it. When a boost starts or ends, the daemon converts the volume, so the
loudness doesn't jump. The mixer sets a boost too, in the details of a sound device.

- A boost needs the package `lsp-plugins-lv2` (on Arch Linux; elsewhere the LV2 plugins of LSP), like
  [even loudness](channels/applications.md#even-loudness). Without it, the log has a warning, and nothing gets louder.
- It works for sound devices with one channel (mono) or two (stereo). A surround output gets no boost, and the log
  has a warning.
- A boost runs while the daemon runs. When the daemon stops, the sound device plays without it.

The daemon applies a change when it loads the file again: a new boost starts, and a new value for a boost that runs
applies without a gap in the sound.

## `[metrics]`

The daemon can serve its metrics to [Prometheus](https://prometheus.io/), a program that collects numbers over time:
whether the control surface is connected, which channel each slot shows, which states are on, how often you press each
button. Grafana can then draw them on a dashboard.

```toml
[metrics]
enabled = true
listen = "0.0.0.0"   # Prometheus runs on another machine
port = 9798
```

| Option | Default | Meaning |
|---|---|---|
| `enabled` | `false` | Serve the metrics at `http://<listen>:<port>/metrics`. |
| `listen` | `"127.0.0.1"` | The address to serve them at. `"127.0.0.1"` keeps them on this computer; `"0.0.0.0"` serves them to every network the computer is in. |
| `port` | `9798` | The TCP port. |

The metrics have no password. With `listen = "0.0.0.0"`, everyone in your network can read them, including the names
of the applications that play and of your states. A reload takes every option: the daemon moves or stops the
metrics without a restart. If the port is taken, the log says so and the daemon runs on without metrics.

Prometheus reads the metrics with a job like this one in its `prometheus.yml` (`desktop` is the name of the computer
that runs the daemon):

```yaml
scrape_configs:
  - job_name: xtouch-daemon
    static_configs:
      - targets: ["desktop:9798"]
```

[Metrics](../reference/metrics.md) lists every metric and its labels.

Next: [Commands](../reference/commands.md), [Troubleshooting](../guides/troubleshooting.md).
