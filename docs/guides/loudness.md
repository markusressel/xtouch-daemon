# Loudness normalization

Videos, music and games play at different loudness, so you keep reaching for the fader. EasyEffects is a program for
PipeWire that changes the sound of everything you play before it reaches your headphones or speakers. Its Autogain
plugin evens out the loudness. With this guide, one button of the control surface switches EasyEffects on and off,
and its LED shows whether it is on.

EasyEffects works on all outputs at once, not on one strip. The button belongs on a strip you always have, e.g. the
main output.

## Set up EasyEffects

1. Install EasyEffects 8 (on Arch Linux, the package `easyeffects`). Version 7 has no `--bypass-toggle`, so the
   button does not work with it.
2. Run it as a service, so it works without a window. In your session, start `easyeffects --service-mode`, or let
   your desktop start it at login.
3. Open EasyEffects, go to the output effects, and add the **Autogain** plugin. Save it as a preset if you like.

The button only works while EasyEffects runs. Without it, a press does nothing but log a warning, and the LED stays
dark.

## Map the button

Give Solo of the strip that shows your main output the action and the LED `easyeffects`:

```toml
[channel.out]
type = "output"
solo = { press = "easyeffects", led = "easyeffects" }   # a press switches EasyEffects, the LED is lit while it is on
```

A press runs `easyeffects --bypass-toggle`, which switches the global bypass of EasyEffects. The LED is lit while the
effects are on, and dark while they are bypassed. The daemon asks EasyEffects every 2 seconds
(`easyeffects -b 3`), so the LED follows a switch you make in the EasyEffects window, too.

Both words work on any strip and button, see [Buttons and LEDs](../configuration/strip/leds.md#actions). If you need
something else, e.g. a preset, run the program yourself with
[`{ run = [...] }`](../configuration/strip/leds.md#run-a-program).
