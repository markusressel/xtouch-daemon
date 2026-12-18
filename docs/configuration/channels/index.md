# Channels

A channel is what one strip controls, such as your speakers or all your browsers together. You write one
`[channel.<id>]` section per channel in the [configuration file](../index.md). The id (lower case letters, digits and
`_`) is how slots, conditions and Home Assistant name it. A strip controls the channel when a
[slot](../slots.md#slots) names it.

```toml
[channel.mic]          # the id is "mic"
type = "input"         # it controls a microphone
label = "Mic"          # the top line of the LCD
color = "red"          # the backlight

[slots]
4 = "mic"              # strip 4 controls it
```

`type` says what the channel controls:

| `type` | The channel controls | Page |
|---|---|---|
| `output`, `input` | A sound device | [Devices](devices.md) |
| `apps` | All streams of a group of applications | [Applications](applications.md) |
| `person` | A person of the voice chat | [People and the voice chat](people.md) |
| `homeassistant` | Whatever Home Assistant says | [Home Assistant](../../guides/home-assistant.md) |
| `custom` | A value that your own programs read and set | [Custom channels](custom.md) |

The `auto` strips and the empty slots (`-`) are not channels: see [slots](../slots.md#slots).

## Options for slots

Six options of a channel are not about its strip but about how slots use it:

- `tags` is a list of words that group channels, for example `tags = ["outs"]`. A
  [pool of your own](../slots.md#pools-of-channels) lists them with `"#outs"`.
- `in_pool` is `true` by default. It matters only for an `apps` or `person` channel that no slot names: the pools
  `apps`, `people` and `auto` still hand it out, with all its streams on one strip. `in_pool = false` keeps it
  out, so it shows up only on a slot that names it.
- `absent_after` is a number of seconds (3 by default). A channel with nothing to control any more still counts as
  present for that long, so `if present` doesn't flicker when your Bluetooth headphones go away for a moment.
- `present_after` is a number of seconds (0 by default). The channel counts as present only after it had something to
  control for that long. A short sound then never takes a slot: with the channel below, a notification of your chat
  application plays without a strip, and a voice message that plays longer than 5 seconds gets one.

  ```toml
  [channel.chat]
  type = "apps"
  label = "Chat"
  match = ["telegram"]
  present_after = 5   # notifications are shorter: they get no slot
  ```

- `needs_player` is `false` by default; it works on an `apps` channel. With `true`, the sound of the application
  counts only while the application also has a media player that plays or is paused. Media players are what
  desktop media keys and `playerctl` control. Telegram, for example, opens one for a voice message, a video or an
  audio file, but not for the sound of a notification. So with the channel below, a notification never takes a
  slot, and a voice message gets one right away, without the wait of `present_after`. The player shows up within
  about 2 seconds of the sound, because the daemon looks for media players every 2 seconds.

  ```toml
  [channel.chat]
  type = "apps"
  label = "Chat"
  match = ["telegram"]
  needs_player = true   # notifications have no media player: they get no slot
  ```

  A paused media player keeps the channel present, like any `apps` channel's, also after its sound stopped. Telegram
  closes its player when you close the viewer of a video. The daemon finds the player by the processes of the
  channel's `match`, like `keep_while_visible` finds the window.

- `keep_while_visible` is `false` by default; it works on an `apps` channel. With `true`, a window of the application
  that you can see on a screen keeps the channel present after its sound stopped, e.g. while you read the chat
  between two voice messages. `absent_after` counts from when the window is gone: you switched to another
  workspace, minimized it or closed it. A window alone doesn't make the channel present: it has to play first. The
  daemon finds the window by the processes of the channel's `match` (`Telegram` for `match = ["Telegram"]`). It
  sees the windows on X11 only; on Wayland the option does nothing.

## Options of every audio channel

These options apply to `output`, `input` and `apps` channels. Strings need their quotes: `color = "red"`.

| Option | Default | Meaning |
|---|---|---|
| `label` | see [Labels](#labels) | The top line of the LCD. `apps` channels need one. |
| `long_label` | `label` | The name of the channel outside the LCD, e.g. `"Main output"`, in the status bar, the mixer, the editor and Home Assistant: up to 60 characters, any letters. See [Long labels](#long-labels). |
| `color` | `"white"` | The LCD backlight: `"off"`, `"red"`, `"green"`, `"yellow"`, `"blue"`, `"magenta"`, `"cyan"` or `"white"`. Also `"homeassistant"`, `{ watch = "command" }` or `{ poll = "command" }`: the color comes from Home Assistant or from a program of your own ([Bindings](../strip/bindings.md)). The backlight is dark while the strip has nothing to control, unless `lit_when_idle` is on. |
| `lit_when_idle` | `false` | `true` keeps the backlight on while the strip has nothing to control (no application plays, the output is not there). On an `apps` channel that played before, the fader stays at its volume too, and the fader and Mute set what its next stream plays at. Otherwise the fader goes to the bottom. |
| `meter` | `true` | `false` turns the LED meter of this strip off. It works only if `behavior.meters` is on. `"homeassistant"`, `{ watch, min, max }` or `{ poll, min, max }` show a level from Home Assistant or a program, see [Bindings](../strip/bindings.md). |
| `meter_point` | `behavior.meter_point` | Where the meter takes the level: `"pre_fader"` before the volume and Mute of the strip, `"post_fader"` after them. See [Meters](#meters). |
| `rec` | `"recording"` | What the Rec button does and what its LED shows. A word (`"recording"`, `"playing"`, `"default"`, `"muted"` or `"off"`) sets only the LED; a table such as `rec = { press = "default" }` sets what a press does. See [Buttons and LEDs](../strip/leds.md). |
| `solo` | `"off"` | The same for the Solo button. |
| `mute_led` | `"on"` | The LED of Mute while the strip is muted: `"on"` lit, `"flash"` flashing, which is harder to miss, e.g. on a microphone. |
| `select` | What the type does | The same for the Select button, see [Elements of a strip](#elements-of-a-strip) and [Buttons](../strip/leds.md#buttons). |
| `min_volume` | `0` | The volume of the fader at the bottom, 0 to 200 percent. |
| `max_volume` | `behavior.max_volume` (130) | The volume of the fader at the top, 0 to 200 percent. |
| `encoder` | `"balance"` on `output` and `input` strips, `"media"` on `apps` strips | What the encoder does: a mode, or a value of your own, see [Encoders](../strip/encoders.md). |
| `fader` | `"volume"` | `"homeassistant"` gives the fader to Home Assistant ([Encoders](../strip/encoders.md#fader-homeassistant)); `{ set, watch, ... }` binds it to programs ([Bindings](../strip/bindings.md)). With either, the encoder sets the volume. |
| `lcd` | The volume (`46%`) or `muted`; while there is nothing to control, `off` on `output` and `input` channels, `idle` on `apps` channels | The second line of the LCD: `"homeassistant"`, `{ watch }` or `{ poll }`, see [Bindings](../strip/bindings.md). |

The `behavior.*` defaults come from the [`[behavior]` section](../behavior.md#behavior).

### Where else the options work

- **Pools and places.** The look options (`color`, `lit_when_idle`, `meter`, `meter_point`, `rec`, `solo`, `mute_led`) also
  work in the built-in pools (`[pool.apps]`, `[pool.auto]`, `[pool.devices]`) for every strip they fill, and in a
  place of a slot for that slot only: `{ show = "mic", color = "blue" }` (see [Places](../slots.md#places)). A place
  of `apps`, `auto` or `devices` also takes `encoder`, `min_volume` and `max_volume`. `label`, `select`, `fader` and
  `lcd` only work on the channel itself.
- **`homeassistant` channels** take only `label` and `color`; the rest is an entity in Home Assistant, see the
  [Home Assistant guide](../../guides/home-assistant.md). **`person` channels** have
  [options of their own](people.md#the-strips-of-people).

## Labels

A label is the top line of the LCD: at most 7 ASCII characters. The bottom line shows the volume, or the state of
the strip (`muted`, `idle`, `off`). Where a row lists several sources, the first one that exists wins:

| Strip | Label |
|---|---|
| `output`, `input` | The label of the [choice](devices.md#choices) shown, or of the active [profile](devices.md#profiles), else `label`, else the start of the description of the sound device (`"Output"` or `"Input"` without `device`). |
| `apps` | `label`. |
| Pools `apps` and `auto` in a slot | The alias of the application from [`[aliases]`](../behavior.md#aliases), or its name. An application of an `apps` channel keeps the `label` of that channel. |
| Pool `devices` in a slot | The start of the description of the output or input. |
| `person` | `label`, else the first name of `person`. People from a pool show their name. |
| `homeassistant` | What Home Assistant sets, until then `label`. |

### Long labels

Seven characters are often too few: `Speaker` fits, `Speakers` doesn't. Where there is more room than on the LCD,
e.g. in your [status bar](../../guides/status-bar.md), `long_label` gives the full name:

```toml
[channel.out]
type = "output"
long_label = "Main output"

[[channel.out.choices]]
label = "Speaker"
long_label = "Speakers"
device = "alsa_output.pci-0000_11_00.4.iec958-stereo"

[[channel.out.choices]]
label = "Phones"
device = "alsa_output.pci-0000_11_00.4.analog-stereo"
```

The long label goes with the label that the LCD shows. While the strip shows `Speaker`, the long label is
`Speakers`. While it shows `Phones`, a choice without a long label, the long label is `Phones` too: the long label of
the channel, `Main output`, counts only while the LCD shows the channel's own label. Every channel with a `label` can
have one, and so can a [choice](devices.md#choices), a [profile](devices.md#profiles) and a
[place in a slot](../slots.md#places) that sets `label`.

Where the long label shows:

- Your [status bar](../../guides/status-bar.md) shows the long label that goes with the LCD.
- The [mixer](../../guides/mixer.md) names a row by the long label of the channel (`Main output`), and its choices by
  theirs (`Speakers`).
- The editor of the GUI names channels and choices by their long labels in its lists; a choice shows its label below
  it (`LCD: Speaker`).
- In [Home Assistant](../../guides/home-assistant.md), the names of a channel's entities start with its long label,
  and the sensors of the slots have it as the attribute `long_label`. The options of the select of a channel with
  choices stay the labels, so automations that pick a choice keep working.

## Volume range

The fader and the encoder cover `min_volume` at the bottom to `max_volume` at the top (the travel in between is
mapped [below](#100-at-the-0-db-mark)). Without them the range is 0 % to `behavior.max_volume` (130 % by default).
For example, speakers that need amplification:

```toml
[channel.desk]
type = "output"
device = "alsa_output.usb-Generic_USB_Audio-00.analog-stereo"
label = "Desk"
min_volume = 50
max_volume = 200
```

- Above 100 % the sound server amplifies the audio in software.
- `min_volume` must be below `max_volume`.
- [Profiles](devices.md#profiles) and [choices](devices.md#choices) can have a range of their own.
- `homeassistant` channels have no range: Home Assistant decides what their fader means.

### 100 % at the 0 dB mark

On a strip whose range goes above 100 %, the daemon puts 100 % volume at the 0 dB mark of the scale next to the
faders (77 % of the travel by default), see [the volume scale](../behavior.md#the-volume-scale).

With `max_volume = 200` (the top 23 % of the travel amplify) and `min_volume = 0`:

| Fader position | One linear scale, 0 to 200 % | Two parts, as the daemon does it |
|---|---|---|
| bottom | 0 % | 0 % |
| half way | 100 % | 65 % |
| 0 dB mark (77 %) | 154 % | 100 % |
| top | 200 % | 200 % |

## Elements of a strip

| Element | What it does on an audio strip |
|---|---|
| ![](../../images/controls/fader.png){ .xt-icon } Fader | Sets the volume while you touch it, and follows changes made elsewhere. The LCD, ring and [meter](#meters) show the volume, the encoder's value and the level. |
| ![](../../images/controls/encoder.png){ .xt-icon } Encoder | What `encoder` says, see [Encoders](../strip/encoders.md). |
| ![](../../images/controls/mute.png){ .xt-icon } Mute | Toggles mute. Its LED is on while muted. |
| ![](../../images/controls/rec.png){ .xt-icon } Rec, Solo | Their LEDs are [indicators](../strip/leds.md#indicators), such as "an application records". A press does nothing, except Rec on an output with [profiles](devices.md#profiles) and Solo on the strips of the [chord](../slots.md#controls-and-the-chord). |
| ![](../../images/controls/select.png){ .xt-icon } Select | On `output` and `input` strips: makes the sound device the default, or with [`choices`](devices.md#choices) goes to the next one. On application strips: starts the application if there is a [`launch`](applications.md#launching-the-application), else nothing. |

!!! tip "Other actions"

    Every channel can give Rec, Solo and Select other actions for a press and a hold: see
    [Buttons](../strip/leds.md#buttons). [`[controls]`](../slots.md#controls-and-the-chord) does it for a slot,
    whatever it shows.

A strip with nothing to control goes dark and its fader glides to the bottom. When the output or application is
back, the fader goes up to its volume again.

## Meters

![The meter: green LEDs from SIG at the bottom, then orange, and the red clip LED at the top](../../images/controls/meter.png){ .xt-part width="56" }

The LED meter has seven LEDs for the level (green, then orange) and a red one at the top. It shows the peak level of
what the strip controls, 40 times a second: the lowest LED lights at -60 dB, the seventh just below full scale, and
a peak at full scale also lights the red LED for half a second. By default it rises and falls at once, except by a
single LED: that dip shows only when it lasts 50 ms, so the meter doesn't flicker with the music.
[`meter_smoothing`](../behavior.md#meter-smoothing) picks another way.

The meter lights up with what you hear. Bluetooth headphones play the sound about a quarter of a second after the
application sends it, so the meter of an application or an output that plays on them waits that long too. A browser
delays its video for the same reason. The meter of an input doesn't wait: it shows what you say, as you say it.
To see the level as the application plays it instead, turn this off:

```toml
[behavior]
meter_latency = false
```

`meter_point` says where the level is taken, like the pre-fader and post-fader meters of a hardware mixer.
`"pre_fader"` (the default) takes it before the strip's volume, so the meter keeps showing the audio while the
fader is down. `"post_fader"` takes it after the volume and Mute: what you hear, dark while muted.

What each type of channel shows:

| Type | `"pre_fader"` | `"post_fader"` |
|---|---|---|
| `output` | PipeWire's monitor of the output, before its volume and Mute. | The monitor level times its volume, nothing while muted. |
| `apps`, `auto` | The audio of the streams with their volume taken out again, so the fader doesn't move the meter. **Dark while muted or at volume 0:** PipeWire applies the volume and Mute inside the stream, so the audio is gone. | The streams as they play. |
| `input` | The input with its volume taken out again. Dark while muted or at volume 0. | The input as applications get it. |
| `person`, people | The voice before the person's volume (see the [bridge](../../reference/voice-chat-bridge.md)). | The voice after their volume, dark while muted. |
| `homeassistant` | The meter entity, see [Home Assistant](../../guides/home-assistant.md). | |

The first that sets `meter_point` wins: the place in the slot, the channel (or the pool that fills the strip),
`behavior.meter_point`. For example, `meter_point = "post_fader"` on `[channel.out]` shows what goes out of the
speakers.

Taking the volume out is exact while the volume stays the same. The audio follows a moved fader a few hundredths of
a second late, which would show a loud peak and the red LED. So for 0.3 s after a change the meter takes out the
highest volume of that time and shows too low for a moment instead. The same delay is why a muted application's
meter falls over a moment instead of at once.

Only an output has a real pre-fader meter. PipeWire takes the volume and Mute of an application or an input inside
it, and offers no audio from before them, so the daemon can only divide the volume out again. Where nothing is left
(muted, or at 0), there is nothing to show. A hardware mixer, or a mixer program such as a DAW, measures before its
own fader instead.

## Empty slots

```toml
[slots]
4 = ["game if gaming", "-"]   # dark while not gaming
```

`-` is a dark strip that does nothing. Its fader stays at the bottom.
