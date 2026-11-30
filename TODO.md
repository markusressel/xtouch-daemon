# TODO

## The Game strip starts at 0 %

The strip of the `game` channel starts at 0 % when a game starts, even though its volume was set to something else
before. Two possible causes, not checked yet:

- Ours: gaming builds a new mixer (the prototype of slots), so the strip is new and has forgotten its volume
  (`AppGroupStrip.group_volume`); until the game has a stream the fader is down ("idle"), then it shows the volume
  the stream starts with. Step 5 of the slots (`docs/development/history/slots.md`) keeps one controller per channel
  for as long as the configuration, which fixes this within a run.
- PipeWire's: WirePlumber restores the volume of a stream by its properties (mostly `application.name`). Games under
  Proton/Wine often have a generic or changing name, so nothing is restored.

Next time a game starts: `pactl list sink-inputs` shows its `application.name` and the volume it starts with. If
PipeWire doesn't restore it, remember the volume per game ourselves.

## Disconnect on the device

Pull only the USB cable while the device stays on. Do its faders, LCDs and LEDs stay as they were, or does it reset
them? (`docs/reference/hardware.md`, "Disconnect", says it is not known yet.)

---

- detect broken touch on faders, by tracking whether a user changes the fader value without "touch signal" a couple times "in a row" (e.g. 3 times). We should have some statistical model to ensure we don't get false positives. When 
  we detect this, we can show a warning in the main screen, over the preview or something, so the user can jump to the settings menu where he can disable touch on that broken fader easily. Maybe we should even let the user disable it right from the warning, so he doesn't have to go to the settings menu.

