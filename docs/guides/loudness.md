# Loudness normalization

Videos, music and games play at different loudness, so you keep reaching for the fader. There are two ways to even
that out, both with a button of the control surface to switch it off and on:

- For one [channel](../configuration/channels/index.md), e.g. your browser: the daemon runs a filter for that
  channel alone. Its fader keeps working as
  before. See [One channel](#one-channel).
- For everything at once: EasyEffects, a program for PipeWire, works on all your outputs. The faders of applications
  then only set how loud they are against each other. See [Everything at once: EasyEffects](#everything-at-once-easyeffects).

## One channel

1. Install the LV2 plugins of LSP Plugins (on Arch Linux, the package `lsp-plugins-lv2`). The daemon uses their
   Autogain, which measures how loud the sound is and turns it up or down.
2. Give the channel `loudness = "on"` (or `"off"`, to start it switched off), and a button that switches it:

```toml
[channel.browser]
type = "apps"
match = ["@browsers"]
label = "Browser"
loudness = "on"          # every video plays about as loud as the others

[channel.browser.solo]
press = "loudness"       # Solo switches the even loudness off and on
led = "press"            # lit while it is on
```

`browser` is a channel of the type `apps`. The browser plays into the filter, and the fader sets the volume of what
comes out of it: turn it down, and the browser stays quieter. For music, or for a voice chat, add
`loudness_profile = "music"` or `"speech"`: the [profiles](../configuration/channels/applications.md#profiles) even
out each kind in its own way. The details are in
[Even loudness](../configuration/channels/applications.md#even-loudness).

## Everything at once: EasyEffects

EasyEffects changes the sound of everything you play before it reaches your headphones or speakers. Its Autogain
plugin evens out the loudness of all of it together. One button switches EasyEffects on and off, and its LED shows
whether it is on.

EasyEffects works on all outputs at once, not on one strip. The button belongs on a strip you always have, e.g. the
strip of your main output.

### Set up EasyEffects

1. Install EasyEffects (on Arch Linux, the package `easyeffects`).
2. Run it as a service, so it works without a window. In your session, start `easyeffects --service-mode`, or let
   your desktop start it at login.
3. Open EasyEffects, go to the output effects, and add the **Autogain** plugin.

The button only works while EasyEffects runs. Without it, a press only writes a warning in the log, and the LED stays
dark. Let EasyEffects run all the time: when it quits, the applications move to another output, and a browser may
pause its video.

### Map the button

Give Solo of your main output the press `{ easyeffects = "effects" }`, and let its LED show what the press does:

```toml
[channel.main]
type = "output"

[channel.main.solo]
press = { easyeffects = "effects" }   # a press switches the effects of EasyEffects on and off
led = "press"                         # lit while they are on
```

`main` is the channel of your main output. A press switches all effects of EasyEffects on or off, not only Autogain.
The LED also follows a switch you make in the window of EasyEffects.

### Which fader sets the volume

Autogain evens out everything that plays, together. The fader of your main output comes after EasyEffects: it sets
how loud everything is, as before. The faders of applications come before it: they only set how loud the applications
are against each other. Turn the browser down while only the browser plays, and Autogain brings it back up within a
few seconds. While Autogain is on, use the fader of your main output for the volume, or even out
[one channel](#one-channel) instead.

### EasyEffects presets for different situations

EasyEffects keeps sets of effects as EasyEffects presets: e.g. `night`, with a stronger Autogain for quiet evenings.
Save one in EasyEffects (Presets, then Save), and give it a button:

```toml
[channel.main.select]
press = { easyeffects = "preset", preset = "night" }   # loads the EasyEffects preset night
led = "press"                                          # lit while night is the one loaded last
```

The other things a button can switch in EasyEffects are in [EasyEffects](../configuration/strip/leds.md#easyeffects).
