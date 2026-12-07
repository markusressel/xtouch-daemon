# Loudness normalization

Videos, music and games play at different loudness, so you keep reaching for the fader. EasyEffects is a program for
PipeWire that changes the sound of everything you play before it reaches your headphones or speakers. Its Autogain
plugin evens out the loudness. With this guide, one button of the control surface switches EasyEffects on and off,
and its LED shows whether it is on.

EasyEffects works on all outputs at once, not on one strip. The button belongs on a strip you always have, e.g. the
strip of your main output.

## Set up EasyEffects

1. Install EasyEffects (on Arch Linux, the package `easyeffects`).
2. Run it as a service, so it works without a window. In your session, start `easyeffects --service-mode`, or let
   your desktop start it at login.
3. Open EasyEffects, go to the output effects, and add the **Autogain** plugin.

The button only works while EasyEffects runs. Without it, a press only writes a warning in the log, and the LED stays
dark.

## Map the button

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

## EasyEffects presets for different situations

EasyEffects keeps sets of effects as EasyEffects presets: e.g. `night`, with a stronger Autogain for quiet evenings.
Save one in EasyEffects (Presets, then Save), and give it a button:

```toml
[channel.main.select]
press = { easyeffects = "preset", preset = "night" }   # loads the EasyEffects preset night
led = "press"                                          # lit while night is the one loaded last
```

The other things a button can switch in EasyEffects are in [EasyEffects](../configuration/strip/leds.md#easyeffects).
