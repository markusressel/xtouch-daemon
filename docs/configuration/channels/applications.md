# Applications: `apps` channels and `auto`

A strip can control the volume of the applications that play sound, like the per-application sliders in pavucontrol.
There are two ways:

- An `apps` channel is a group of applications that you name, for example every browser. See
  [`apps` channels](#apps-channels).
- The pools `apps` and `auto` put each application that plays on a strip of its own. See
  [`apps` and `auto`](#apps-and-auto).

## `apps` channels

An `apps` channel controls all playback streams of a group of applications at once: one fader sets all of them.

| Option | Default | Meaning |
|---|---|---|
| `type` | required | `"apps"`. |
| `match` | required | Parts of application names or binaries, ignoring case, or [presets](../presets.md) like `"@browsers"`. |
| `label` | required | The top line of the LCD. |
| `long_label` | `label` | The name of the channel outside the LCD, e.g. `"Web browsers"`. See [Long labels](index.md#long-labels). |
| `encoder` | `"media"` | `media`, `volume`, `balance` or `homeassistant`, see [Encoders](../strip/encoders.md). |
| `launch` | none | A command that Select starts while the application does not run, see [Launching the application](#launching-the-application). |
| `launch_when_running` | `false` | Select starts `launch` also while the application runs. |
| `loudness` | none | `"on"` or `"off"`: the applications play at an even loudness, on or off at the start, see [Even loudness](#even-loudness). |
| `loudness_profile` | `"movies"` | `"music"`, `"movies"`, `"speech"` or `"night"`: how `loudness` evens out the loudness, see [Profiles](#profiles). |
| `loudness_profiles` | all four | The profiles the action `loudness_profile` switches through, in this order, e.g. `["movies", "night"]`. `loudness_profile` must be one of them. See [Profiles](#profiles). |

They also have the [options of every audio channel](index.md#options-of-every-audio-channel) and
[`in_pool`](index.md#options-for-slots). This example puts the channel `voip` on strip 2:

```toml
[channel.voip]
type = "apps"
match = ["@voip"]
label = "VoIP"
color = "white"

[slots]
2 = "voip"
```

A stream belongs to the channel when its application name (`application.name`) or binary
(`application.process.binary`) contains one of the `match` entries. `"wine"` matches `wine64-preloader`, `".exe"`
matches Windows games under Proton. `xtouch-daemon list-apps` shows the names and binaries of the applications that
play, and which channel or slot takes each one.

An application belongs to the first `apps` channel in the file whose `match` takes it. To take one application out
of a preset, give it a channel of its own before the channel with the preset: with `[channel.telegram]`
(`match = ["Telegram"]`) above `[channel.voip]` (`match = ["@voip"]`), Telegram is only on its own strip.

[Presets](../presets.md) such as `@browsers` stand for the names of well-known applications of a group. Mix them
with names of your own: `match = ["@voip", "my-voice-app"]`.

| Element | Function |
|---|---|
| Fader | Sets every stream of the group to the same volume, also a stream that starts later. Shows the loudest stream. |
| Encoder | [Encoders](../strip/encoders.md), for all streams. |
| Mute | Mutes all streams, or unmutes them when all are muted, also a stream that starts later. The [LED](../strip/leds.md) is on while all are muted. |
| Select | With `launch`, starts the application: see [Launching the application](#launching-the-application). Else nothing. |
| Meter | The level of all streams together. |

While no stream of the group is there, the backlight is dark, the LCD says `idle` and the fader glides to the bottom.
The channel remembers its volume and its Mute while the daemon runs: when a stream comes back, the fader goes up to
the volume, and the stream plays at that volume, muted if the channel was.

With `lit_when_idle = true`, the strip stays as it was instead: lit, with the fader at the volume. Move the fader or
press Mute, and the next stream plays at that volume. For example, turn down Mumble before you start it again. A
channel that has not played yet has no volume to show, so its fader stays at the bottom.

### Even loudness

Videos and music are mastered at different loudness: one video is quiet, the next one loud. With `loudness`, the
daemon evens that out for the channel:

```toml
[channel.browser]
type = "apps"
match = ["@browsers"]
label = "Browser"
loudness = "on"          # every video in the browser plays about as loud as the others
loudness_profile = "movies"  # quiet dialog up, explosions down

[channel.browser.solo]
press = "loudness"       # Solo switches the even loudness off and on; on, the LCD names the profile
led = "press"            # lit while it is on

[channel.browser.rec]
press = "loudness_profile"  # Rec switches to the next profile: music, movies, speech, night
led = "press"               # lit for a moment, while the LCD names the new profile
```

The daemon runs a filter for the channel: the Autogain of LSP Plugins, which measures how loud the sound is and turns
it up or down. It needs the package `lsp-plugins-lv2` (on Arch Linux; elsewhere the LV2 plugins of LSP). Without it,
the daemon writes a warning in the log, and the channel plays as without `loudness`.

The filter turns quiet parts up, by a few dB at most, and leaves pauses and near silence as they are. It follows
the loudness slowly, so you don't hear it adjust, and turns a sudden loud sound down at once. How much and how fast
depends on the profile.

The filter runs as long as the daemon runs. When the daemon stops, it moves the applications back to your output at
the volume of the strip, so nothing pauses. Until the filter of the next start runs, about 2 to 3 seconds after a
restart, they play without it, at their own loudness.

#### Profiles

`loudness_profile` says what the channel plays, and the filter evens it out to suit:

| Profile | For | Quiet parts come up by at most | What the filter does |
|---|---|---|---|
| `music` | Music | 4 dB | Each track plays about as loud as the next one. Quiet and loud parts within a track stay as they are. |
| `movies` | Films, series, videos | 9 dB | Quiet dialog comes up, and explosions go down, as on a TV at night. |
| `speech` | Voice chat | 15 dB | Each person sounds about as loud as the others. A quiet one comes up more, and quicker. |
| `night` | Films at night, at a low volume | 9 dB | As `movies`, and a short scream or bang goes down at once, as in the night mode of a TV. |

The filter of `movies` follows the loudness over a few seconds, so a scream of half a second gets through nearly as
loud as it is. `night` adds a compressor after it: a quick volume control that turns down whatever is louder than a
threshold, within a few milliseconds. In a film with screams 12 LU (loudness units, as dB) over the dialog, the
loudest moments come out about 10 LU over the dialog with `movies`, and about 7 LU with `night`, with the dialog as
loud.

For a voice chat, the plugin of Mumble or TeamSpeak can even out each person on their own, with the profile `speech`:
see [Even volume of people](people.md#even-volume-of-people).

A video on YouTube comes out of the filter about as loud as it goes in, with each profile: switching the filter on
or off doesn't change the volume, it only evens it out. The action `loudness_profile` switches to the next
profile, and the second line of the LCD shows its name for a moment. `loudness_profiles` says which profiles it
switches through. With two, Rec switches between day and night:

```toml
[channel.browser]
type = "apps"
match = ["@browsers"]
label = "Browser"
loudness = "on"
loudness_profile = "movies"              # starts with movies
loudness_profiles = ["movies", "night"]  # Rec switches between movies and night
rec = { press = "loudness_profile", led = "press" }
```

What you switch with the buttons (`loudness` off or on, and the profile) stays after a restart of the daemon. When you
change `loudness` or `loudness_profile` of the channel in the configuration, the configuration counts again.

#### Tuning a profile

The section `[loudness]` changes how a profile evens out, for every channel that uses it. In the GUI, it is the page
"Loudness" of the settings. Each profile has a table of its own, and an option you leave out keeps its default:

```toml
[loudness.movies]
max_lift = 12      # quiet dialog comes up by up to 12 dB, not 9
peak_cap = 3       # explosions go down sooner
```

| Option | `music` | `movies` | `speech` | `night` | What it does |
|---|---|---|---|---|---|
| `level` | -10 | -10 | -13 | -10 | The loudness, in LUFS, the filter aims at. Higher is louder. What comes out is a few LUFS lower: the defaults bring a YouTube video out as loud as it goes in. |
| `max_lift` | 4 | 9 | 15 | 9 | Decibels a quiet part comes up by at most. 0 only turns loud parts down. |
| `peak_cap` | 6 | 5 | 6 | 5 | Decibels a sudden loud part may stand over `level` before the filter turns it down at once. Smaller evens out more, and makes it quieter. |
| `rise` | 0.5 | 0.5 | 6 | 0.5 | Decibels a second the volume comes up by while it plays quieter than `level`. Slower is less audible. |
| `fall` | 1 | 2 | 12 | 2 | Decibels a second the volume goes down by while it plays louder than `level`. |
| `silence` | -45 | -50 | -45 | -45 | The loudness, in LUFS, below which the volume stays as it is: a pause, the noise of a room. Higher leaves more of the rumble of a quiet scene as quiet as it is. |
| `compress_above` | | | | -9 | Only `night`: decibels over `level` from which the compressor turns a scream or a bang down. Below 0 is under `level`, where the dialog of a film often plays. Smaller turns down more, also of the dialog. |
| `compress_ratio` | | | | 8 | Only `night`: how hard the compressor turns down what is over `compress_above`. 8 turns 8 dB over it into 1 dB, 1 turns nothing down. |

`night` turns everything up by 2 dB after its compressor, as much as the compressor turns the dialog down, so the
dialog plays as loud as with `movies`. With another `compress_ratio` it turns up less or more, along with the
compressor: with a ratio of 1, it turns nothing down and nothing up.

A reload of the configuration sets the new values on the running filters, without a gap in the sound.

The applications of the channel play into the filter at 100 %. The fader sets the volume of what comes out of the
filter, so it works as without `loudness`: down is quieter, also while only one video plays. Mute and the balance act
there too. The strip also counts as muted when you mute all its applications elsewhere, e.g. in the [mixer](../../guides/mixer.md) or pavucontrol, and Mute
then unmutes them. An application you muted yourself stays muted when it moves into the filter. The meter shows the applications as they play, before the filter, with `meter_point = "pre_fader"`, and
what comes out of the filter, after the fader, with `"post_fader"`.

The action `loudness` switches the filter off and on while the daemon runs. `loudness = "on"` starts it on, `"off"`
starts it off: the channel plays through the filter as it is until a press switches it on. Without `loudness`, the
channel has no filter. The filter shows up in
pavucontrol as an output named after the `label`, and its stream as a stream. No slot and no channel shows them.
When the daemon stops, the applications go back to your output, at the volume of the fader.

## `apps` and `auto`

A [pool](../slots.md#slots) hands out applications that you don't list one by one:
`apps` hands out the applications that play, one per slot. `auto` hands out the same applications and the people of
the voice chat: the people fill its slots from the right, the applications from the left (see
[People](people.md#where-people-sit)). A slot without an entry shows `auto`.

```toml
[pool.apps]
from = "left"                 # the side the applications fill their slots from (also in auto)
hold = 5                      # seconds an application keeps its slot after it stopped playing
exclude = ["notification"]    # never these, in apps and auto (replaces the default, speech-dispatcher)
color = "cyan"                # the look of every apps slot

[pool.auto]
color = "cyan"                # the look of the applications on every auto slot

[slots]
5 = [{ show = "auto", encoder = "media", max_volume = 100 }]   # the options of one place
6 = ["people", "apps"]        # a person, else an application
```

What a pool can set:

- The look options of an audio channel ([list](index.md#where-else-the-options-work)) go into `[pool.apps]`,
  `[pool.auto]` or a place of a slot, as the example shows. A place of `apps` or `auto` also takes `encoder`,
  `min_volume` and `max_volume`. For a pool, `encoder` is `pick` by default (an `apps` channel has `media`): `pick`,
  `media`, `volume` or `balance`, see [Encoders](../strip/encoders.md).
- A pool has no `label`: a strip shows the application's alias from [`[aliases]`](../behavior.md#aliases), or its
  name.
- To give the encoder or fader of such a slot to [Home Assistant](../../guides/home-assistant.md), use
  [`[controls]`](../slots.md#controls-and-the-chord), not the place:

  ```toml
  [controls]
  5 = { encoder = "homeassistant" }   # the encoder of slot 5 is an entity in Home Assistant
  ```

How `apps` and `auto` get their applications:

- An application qualifies while at least one of its streams plays (is not paused).
- A browser ends the stream of a paused video a few seconds after the pause. While the media player of the
  application stays paused, the application still counts as playing: its channel stays present and its slot keeps
  it. It stops counting when the player is stopped or closed. An `apps` channel also finds the paused player of its
  applications without a stream, by the names of their processes (`brave` for `@browsers`), so this holds after the
  configuration was loaded again or the daemon started.
- Applications of an `apps` channel that has a slot never go to `apps` or `auto`. Neither do those of `exclude`.
- An `apps` channel without a slot goes in as a whole, on one strip. `in_pool = false` keeps it out. After its
  applications stopped, it stays for its own `absent_after`, not for `hold`.
- Free slots take new applications from the side of `from`, in the order the applications started.
- When the pool has no application for a slot, the slot shows its next candidate.
- An application keeps its slot while it plays and for `hold` seconds after it stopped, so a music player does not
  jump to another strip between two tracks.
- During `hold`, the strip stays lit and its fader stays at the volume of the application. Moving the fader or
  pressing Mute sets what the next sound of the application plays at, even when that sound comes after `hold` and
  on another strip. That is how you turn down a notification sound, which ends before you can reach the fader.
  The daemon sets the new volume as the sound starts, so its first few milliseconds may play at the old volume.
- A newly assigned application keeps its own volume, unless you set one during `hold`.

With the default `encoder = "pick"`, the encoder chooses the application and a push pins it, so it stays after it
stopped playing. See [Encoders](../strip/encoders.md#pick).

A slot of `apps` or `auto` controls its application like an `apps` channel does. Without an application the strip
is dark and does nothing.

## Launching the application

With `launch`, the Select button of an `apps` channel starts an application while it does not run, such as Mumble
or your music player. Any slot can do it with [`[controls]`](../slots.md#controls-and-the-chord), whatever it
shows. Here Select on strip 7 starts Mumble while the [state](../slots.md#states-and-modes) `call` is off (in
`[controls]` a condition is `when = "..."`):

```toml
[controls]
7 = { select = { launch = ["mumble"] }, when = "not call" }
```

On a channel, Select of its strip starts Mumble and connects it to a server:

```toml
[channel.voip]
type = "apps"
match = ["@voip"]
label = "VoIP"
color = "yellow"
lit_when_idle = true
launch = ["mumble", "mumble://markus@voice.example.org/Gaming"]
```

- `launch` is the program and its arguments, as a list. A single string works too and is split like a shell
  splits it, with quotes. Nothing runs through a shell: no `~`, `$VARIABLES`, pipes or `&&`.
- Select starts the command only while the application does not run. It counts as running when:
    - A stream matches `match`.
    - A process runs whose name contains one of the `match` entries (like `processes` of
      [states](../slots.md#states-and-modes)). So a voice chat that makes no sound counts as running. A
      [preset](../presets.md) brings its processes, such as `reaper` for `@steam-games`.
    - A process runs whose name is the program of `launch` (the file name of its first part, for example `mumble`).
      A `launch` in `[controls]` has no `match`, so this is the only check there.
- While it runs, Select does nothing. With `launch_when_running = true` Select starts the command also then.
- The Select LED flashes while the application starts (at most 15 s), then is on while it runs. A second press
  within 5 s does nothing.
- The application runs as a transient systemd user service (`systemd-run --user`), so a restart of the daemon does
  not end it. Its output is in `journalctl --user -u 'xtouch-launch-*'`. Without a systemd user manager it starts
  as a separate process. A program that is not in `PATH` is a warning in the log.
- Only the configuration can start programs, not Home Assistant or MQTT. Only `apps` channels and `[controls]`
  have `launch`.

### Mumble

[Mumble](../../guides/mumble.md) connects to a server and joins a channel when it gets a `mumble://` URL
([Mumble's documentation](https://www.mumble.info/documentation/user/mumble-url/)):

```
mumble://[username[:password]@]<address>[:port]/[channel[/subchannel...]]
```

- The port is 64738 by default. Encode special characters of channel names (`Gaming%20Night`). If the channel can't
  be joined, Mumble stays in the default channel.
- A running Mumble takes the URL too, so `launch_when_running = true` makes Select connect it to the server, and
  `launch = ["mumble"]` without a URL brings its window to the front.
- Leave the password out: the configuration file and the process list would show it.
- For Mumble as a Flatpak (`launch = ["flatpak", "run", "info.mumble.Mumble", "mumble://..."]`), keep `mumble` in
  `match`: the program of `launch` is `flatpak` then.

Next: [People](people.md), [Presets](../presets.md), or the [slots](../slots.md) that show them.
