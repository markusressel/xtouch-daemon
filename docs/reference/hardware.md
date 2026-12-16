# Hardware and protocol

The Behringer X-Touch Extender has 8 strips. It extends the bigger X-Touch (9 faders), but works on its own too: the
daemon drives the X-Touch Extender alone and doesn't drive the bigger desk. Each strip has a 100 mm motorized, touch-sensitive fader, four buttons with
LEDs (Rec, Solo, Mute, Select), an [encoder](../configuration/strip/encoders.md) with a push button and an [LED](../configuration/strip/leds.md) ring, an LED meter, and an LCD with two lines
of 7 characters and one of 8 backlight colors:

![The LCD in each backlight color: white, red, yellow, green, cyan, blue, magenta, and off](../images/controls/colors.png){ .xt-row }

![The meter: green LEDs from SIG at the bottom, then orange, and the red clip LED at the top](../images/controls/meter.png){ .xt-part width="56" }

The meter has 8 LEDs: seven for the level (green, then orange) and a red clip LED at the top. The host sets it to a level
from 0 (dark) to 14. The [table below](#to-the-device) says which LEDs each level lights; only
level 14 lights the clip LED. The X-Touch Extender lets the meter fall by itself, so the host must send the level again to hold it. While audio plays,
the daemon smooths the levels against flicker, as [`meter_smoothing`](../configuration/behavior.md#meter-smoothing)
says. The daemon
sends the level of each strip 40 times a second while audio plays (640 bytes a second for 8 strips, of the 4000 that
the pacing below allows). When the audio stops, it sends nothing, and the
meter falls. A muted strip gets level 0 at once, so its meter goes dark without falling. What the levels
mean on an audio strip, and whether they are taken before or after the fader, is in
[Meters](../configuration/channels/index.md#meters).

![The eight strips as the GUI draws them, from the top: encoder and LED ring, LCD, meter and buttons, fader](../images/device.png)

Mackie Control (MC) is a standard way for a mixing surface and a computer program to talk over MIDI. xtouch-daemon
drives the X-Touch Extender over USB in its MC mode, so it acts as the "host" that a DAW (a music program) would be. The
X-Touch Extender needs no driver: it is a USB class compliant MIDI device, and Linux lists it as a sound card.

[First steps](../getting-started/first-steps.md#set-up-the-device) shows how to switch the X-Touch Extender to MC mode on USB
in its setup menu and how to test it.

## Linux access

Linux lists the X-Touch Extender as a sound card (`/proc/asound/cards`: `XTouchExt ... X-Touch-Ext`) with the raw MIDI device
`/dev/snd/midiC<card>D0`. xtouch-daemon finds the card by its name (`[device] name`) and opens the MIDI device
directly, without ALSA sequencer or JACK.

The user needs read and write access to it. Desktop sessions give it to the logged-in user through the seat (logind).
Without a session, add the user to the `audio` group.

Only one program can have the MIDI device open: close DAWs that use it. While the daemon runs, it has the MIDI device,
and [`xtouch-daemon test`](commands.md#test) then asks the daemon to run the test.

To check the X-Touch Extender, run [`xtouch-daemon test`](commands.md#test), or use "Test the device" in the
[GUI](../guides/gui.md#test-the-device), which draws the X-Touch Extender next to it. Every strip answers its own controls, so
you can check each LED, the ring in each mode, the LCD colors, the meter, the motor and the touch sensor of every
fader by hand, and compare them with the drawing. The labels `dot+c`, `boost+c` and `wrap+c` that the test shows
are ring modes with the `center` bit set in the message of the ring. That bit lights the two LEDs at the ends of the
ring (see the table [To the X-Touch Extender](#to-the-device)).

## Motor faders

- **Touch:** while the touch sensor of a fader feels a finger, the X-Touch Extender doesn't drive its motor: it
  ignores every target. When the fader is let go, it moves to the strip's current value, usually the one that was set
  last. This is the firmware's own lock, not the daemon's (measured 2026-12-16, firmware V1.22, see
  [What ends a touch](#what-ends-a-touch)). A sensor that sticks on locks its motor the same way.
- **What the motor does by itself** (measured 2026-12-10, on a fader with a dead touch sensor and the daemon stopped):
    - A target engages the motor until the fader gets there; then the motor lets go, and a hand moves the fader
      freely. Each new target engages it again.
    - When a touch ends, the X-Touch Extender moves the fader back to the last target it got. A fader with a dead
      sensor never feels a touch end: a hand moves it, and the next target, or a let-go the daemon detects, decides
      where it goes.
    - While the motor drives a fader, the X-Touch Extender reports no positions. A hand that forces the fader against
      the motor is reported, as moves.
    - Mackie Control has no message that stops a motor. Only the touch sensor lets go of it, and no message makes
      the sensor let go (see [What ends a touch](#what-ends-a-touch)).
- **Only a touched fader sets a value:** the daemon counts a fader move only if the X-Touch Extender also reports a touch. The
  touch report comes late: about 50-100 ms after the first moves of a quick hand. So the daemon holds a move that has
  no touch yet for 0.3 s, and does not drive the motor meanwhile. If a touch comes in that time, the hand made the
  move, and the move counts. If none comes, the X-Touch Extender moved the fader itself (e.g. its faders going down after it
  was switched on), and the daemon sends the fader back to its value. A fader whose touch sensor failed can't change
  the volume until you repair it, or until the daemon marks it (see below) or you list it in [`touchless_faders`](../configuration/behavior.md#faders-without-a-touch-sensor). With the option `touch_required = false` of
  [`[device]`](../configuration/behavior.md#device), every move of every fader counts.
- **A broken touch sensor** (`auto_touchless`): the daemon keeps a record per fader of what its touch sensor did.
  It counts three things:
    - **A missed touch:** a move without a touch within 0.3 s (a touch that comes later than the move but within
      that time is no miss). A move counts only if it took the fader at least 5 % of its travel away from its
      value. It doesn't count in the first 3 s after a connect, or when 3 or more faders moved within 1 s of each
      other: then the X-Touch Extender moved them, not a hand.
    - **A stuck touch:** a touch that stays 10 s without a move, and again for each further 10 s. Its motor follows no
      value meanwhile, marked or not, so the daemon also logs a warning once, and the window "Device" of the GUI
      shows which faders it holds until the sensor reports the release (or the control surface goes away). The
      message has a button Hide: it stays hidden until that touch ends, and shows again for another fader that
      sticks.
    - **A working touch:** a touch that ends with a release.

  Each new observation of a fader weighs 0.9 of what came before it, so older ones fade. A new fader starts as if
  its sensor had worked 3 times. The share of failures is (missed + stuck + 0.5) / (all + 1). At 50 % the daemon
  marks the fader: it works like one of the `touchless_faders`, and a touch its sensor reports at that moment lets
  go. At 25 % or less it trusts the fader again. So a new sensor that misses touches is marked after 3 misses, a new
  sensor that sticks after 30 s, and a sensor with a long working history only after about a minute without a move.
  A marked sensor that works again counts again after about 6 touches. Each mark and each trust again is logged as
  a warning or an info, with the record. The records are kept per control surface (by name) in
  `~/.local/state/xtouch-daemon/touch-sensors.json` and survive restarts; the virtual device teaches nothing.
  `touchless_faders` and `touch_faders` override them. With `auto_touchless = false`, a marked fader stays as it is
  set, and the GUI offers to add it to `touchless_faders`.
- **Motion:** a fader glides to a new value instead of jumping there; see [Fader motion](#fader-motion).
- **Startup and shutdown sequences:** after a connect the strips light up and their faders come up; when the daemon
  stops they go dark and their faders go down. By default the strips come one after the other from the left at
  startup, and from the right at shutdown; `[device] startup` and `shutdown` choose others, see
  [Startup and shutdown sequences](../configuration/behavior.md#startup-and-shutdown-sequences). The X-Touch Extender can't
  blink a ring and has no brightness levels, so the light effects are steps of on and off. In the sequence `show`,
  each fader moves only twice, smoothly: up with the light and down with it (at startup to its value, at shutdown to
  the bottom).
- **Disconnect:** an X-Touch Extender that goes away (unplugged or switched off) gets no shutdown sequence: nothing reaches it
  any more. When only the USB cable is pulled while it stays on, its meters fall to zero, and everything else stays:
  the faders, the LCDs and the LEDs. Switched off, its faders stay where they are; switched on again, it moves them to
  the bottom by itself.
- **Reconnect:** when the X-Touch Extender comes back while the daemon runs, the daemon draws every LCD and LED anew at
  once, without the startup sequence, and assumes each fader where it left it. It can't tell a pulled cable from an
  X-Touch Extender that was switched off and on, so it sends each fader its value again all the same: after a power
  cycle the fader comes back from the bottom, after a pulled cable it doesn't move. Another control surface the daemon
  switches to (another `name`, or `virtual`) gets the startup sequence.
- **Start:** the X-Touch Extender can't tell where its faders are. It reports a position only while a finger moves a fader,
  not after a connect, not on the host query, not after a motor move. So after the first connect a fader is assumed at
  the bottom, where the daemon leaves the faders when it stops, and glides from there. If it was moved while the daemon
  did not run, the fader is not at the bottom, and the volume that its first move sets jumps from where the fader
  really is.
- **Fast moves:** a fader moved by hand sends many positions per second. The daemon sets one volume at a time: while
  the sound server still works on one, newer positions replace each other, and only the latest is set next. So a
  slow sound server doesn't build up a queue.

### What ends a touch

Measured 2026-12-16 on firmware V1.22 (the version query `F0 00 00 66 15 13 F7` answers `V1.22`), with the daemon
stopped: a finger rested still on fader 8, so its sensor reported a touch and no release. After each message below,
fader 8 got a new target, 3 s apart, alternating between 20 % and 80 %:

| Message | What happened |
|---|---|
| A target alone (3 times) | The motor didn't move. |
| `0E 07 <v>`, touch sensitivity of fader 8, for v = 0..9 and 127 | Nothing: no release, the motor didn't move. |
| `0C 00`, then `0C 01` (touchless movable faders) | Nothing. |
| `09 00` (recalibrate the faders, in Ardour) | Nothing. |
| `0F 7F` (go offline) | Nothing. |
| `61` (all faders to the bottom) | Fader 8 stayed. The others were at the bottom already, so this shows nothing about them. |
| `08 00` (reset, in Ardour), `63` (reset, in Mackie Control) | Nothing. |

The X-Touch Extender answered none of these messages. So while a sensor reports a touch,
nothing the host sends moves that fader's motor or ends the touch; only the sensor's release does, or switching the
X-Touch Extender off and on (its faders go to the bottom and come back with the next targets).

**Touch sensitivity (`0E`):** Mackie Control documents `F0 00 00 66 15 0E <fader 0..7, 8 the master> <value> F7`
(values 0..5, default 3; Ardour allows 0..9). On the X-Touch Extender it changes nothing we could measure with a finger: at 0 and at 5, a
finger tapping fader 8 gave the same touches and releases, a touch held during the change stayed, and a higher value
doesn't bring back a dead sensor. The daemon doesn't send it.

## Fader motion

The X-Touch Extender moves a motor fader straight to each position it gets, as fast as the motor can. Sent only the
new volume, a fader would jump, and a volume that changes in small steps (dragged in the volume control of your
desktop) would jerk along, stopping and starting at each step. So the daemon drives each motor itself, in small steps:

- **Steps:** while a fader moves, the daemon sends it a new position every 10 ms (100 times a second). Fewer would
  look jerky; more would only fill the MIDI connection, as the motor can't follow them.
- **A spring:** the fader follows its target like a weight on a spring that is damped just enough not to swing past
  it (critically damped). It is fastest near the start and slows down before it arrives, so it never overshoots.
  `[faders] glide` is how long it takes, about: 100 ms by default (see [`[faders]`](../configuration/behavior.md#faders)).
- **Ease-in:** a spring pulls hardest at the very start, so on its own it would start the motor with a kick that
  can be heard. The daemon lets each move come up to speed over `[faders] ease_in` (50 ms by default): the step the
  spring asks for grows from nothing to all of it. It does so when a fader starts from rest and where it turns
  around. Measured with a microphone, 50-75 ms start more quietly than none; longer ones make the fader faster, and
  louder, in the middle.
- **Speed carries over:** when the target moves on while the fader is on its way, the spring keeps its speed and
  turns to the new target. A volume dragged elsewhere, which arrives in steps of 1-2 %, becomes one even movement.
  A hand that lets go of a fader starts the next glide from where the hand left it.
- **Slow moves:** two moves use `[faders] slow_glide` (300 ms by default) instead, until the fader has arrived: a
  fader put away to the bottom (its strip goes dark: the daemon stops, an application ended, a reload), and the first
  move after a connect, from the bottom. Both are long moves to or from the bottom. After a fast move the motor stops
  a little short of the bottom; a slow one gets there. We also tried sending the position again, and a nudge (a little
  up, then down): both worked less well.
- **Bottom clearance:** a fader that rests against its bottom end stop knocks when it leaves it. So the volume 0
  sits `[faders] bottom_clearance` above the bottom (2 % of the travel by default), and the rest of the travel
  covers the volumes as before. A fader pulled below it by hand reads 0 and stays there: lifting it would knock
  against the end stop right away. When the daemon stops, the faders go all
  the way down, where the X-Touch Extender also puts them when it is switched off.
- **Top clearance:** the motor can't quite reach the top end stop. Sent there, it keeps pushing, also against a hand
  on the fader (most of all on a fader without a working touch sensor, whose motor nothing lets go of). So the top
  of the scale sits `[faders] top_clearance` below the end stop (2 % by default). A fader pushed above it by hand
  reads the top and stays where you left it, like at the bottom. It goes back below the clearance only when the
  value moves away from the top. The last millimeter below the top end stop can't be held: the X-Touch Extender
  reports its highest position (16380) a little below the end stop, and its motor holds a fader where that position
  reads. Let go there, a fader slides down that little bit. At the bottom, 0 reads up to the end stop itself.
- **Arriving:** a glide counts as arrived once the fader is within 4 steps of its target (0.02 %) and barely moves.
  Then the daemon sends the exact target, and sends it twice more, after 0.15 s and 0.4 s, in case the motor stopped
  short of it. Not to a fader in `touchless_faders`: each target engages its motor again, against a hand that may
  grip the fader.
- **Faders without a working touch sensor** (`touchless_faders`, and those the daemon marked): a move counts as a touch, and half a second without
  a move as letting go. Let go within 2 % of its value, the fader stays where the hand left it: the daemon sends that
  place once as its target, so the X-Touch Extender doesn't move it back to an older one, and the motor has nothing
  to push. Further away, it glides to its value as other faders do. While the daemon moves such a fader (its value
  changed elsewhere), its motor pushes against a hand that grips it: nothing tells the X-Touch Extender about the
  hand. The touch its sensor reports counts for nothing, so a sensor that sticks on doesn't keep the daemon from
  counting its moves; a release still lets go at once. Its motor stays still all the same while the sensor sticks
  on: that lock is the X-Touch Extender's (see [What ends a touch](#what-ends-a-touch)). This works for a fader with a flaky sensor too. Stopping the daemon waits for that. A last jump of 48 steps (0.3 %) made the motor click as it
  stopped in about a fifth of the moves; with 4 steps it rarely does.
- **Hands first:** while a finger is on a fader, its motor stays still (see [Motor faders](#motor-faders)).
- **The startup and shutdown sequence `show`:** the faders rise and fall with the light of their strips, at the pace
  of the sequence (`startup_show_step`), not with the spring. The other
  [sequences](../configuration/behavior.md#startup-and-shutdown-sequences) don't move the faders themselves: they
  glide as usual.
- **The [virtual device](../getting-started/without-a-device.md):** the daemon tells the GUI where each gliding fader is, how fast it goes, where to,
  with which glide time (`glide` or `slow_glide`) and how far it came up to speed. The GUI draws the rest of the glide with the same steps, so the faders in the window move as
  the real ones do.
- **No overshoot, no speed limit:** a spring that swings past its target makes a motor fader look broken, so the
  damping is fixed. A speed limit would make long jumps calmer, but `glide` already sets the pace of every move.

**Motor noise:** slight steps can be heard while a fader moves, more above about 70 %. They come from the
X-Touch Extender, not from the positions sent: a perfectly even 14-bit ramp at 100 Hz sounds the same. The motor control
works in small steps (the positions the X-Touch Extender reports are multiples of 4, so 12 bits), and the slider has
play on its rail: the belt tilts it one way going up and the other way going down, which clicks. Don't grease it:
the touch sensing goes through the knob and slider. Some strips rattle more than others with any curve, and a fader
that leaves the bottom knocks against its end stop. The measurements behind this section and the defaults of
`[faders]`: [The sound of the motor faders](../development/design/fader-sound.md).

## The virtual device

`xtouch-daemon virtual-device` and the GUI simulate the X-Touch Extender, byte for byte, on a Unix
socket in the runtime directory instead of `/dev/snd`. The daemon keeps its own copy of what the X-Touch Extender
shows, built from the messages it sends with the same code; that copy is what the GUI draws. The virtual device does
what this page describes of the X-Touch Extender:

- the messages of [Protocol](#protocol), both ways;
- the LCD as two lines of characters across the strips;
- a touch on a fader, and positions reported in steps of 4;
- the motor, which moves only when the host sets a value or a finger lets go, never under a finger;
- a fader whose touch sensor failed: it reports no touch;
- switching it off and on: its host query, everything dark, and the faders going down by themselves and reporting
  it.

While the X-Touch Extender is not there, the daemon looks for it every 2 seconds. It looks for the virtual device
every 0.1 seconds: Play in the GUI opens it, and the daemon connects to it right away.

What is assumed: how fast the motor goes (0.1 s over the whole travel), how fast a meter falls (one level per
0.15 s), and when the touch of a quick hand comes (70 ms after its first move).

## Protocol

The Mackie Control protocol; the X-Touch Extender is an MCU XT (model id `0x15`). Verified on the X-Touch Extender (2026-11-15); the text marks what is not.
`n` is the strip, 0..7. Notes, control changes (CC) and channel pressure are on MIDI channel 1 (status `90`,
`B0`, `D0`); pitch bend uses the channel of the strip (`En`).

### From the X-Touch Extender { #from-the-device }

| Element | Message |
|---|---|
| Host query | `F0 00 00 66 15 01 <7 byte serial> <4 byte challenge> F7`, sent by the X-Touch Extender on its own after it starts. In Mackie Control a host answers it; the X-Touch Extender works without an answer, and the daemon sends none. |
| Fader | Pitch bend on channel `n`: `En lsb msb`, 14 bits (`0x0000..0x3FFF`) |
| Fader touch | Note `0x68 + n`, velocity `7F` touched, `00` released |
| Buttons | Note on, velocity `7F` pressed, `00` released: Rec `0x00 + n`, Solo `0x08 + n`, Mute `0x10 + n`, Select `0x18 + n` |
| Encoder turn | CC `0x10 + n`: `01..3F` clockwise, `41..7F` counter-clockwise (the low 6 bits are the steps) |
| Encoder push | Note `0x20 + n` |

### To the X-Touch Extender { #to-the-device }

| Element | Message |
|---|---|
| Fader motor | Pitch bend, like the fader position |
| Button LEDs | Note of the button, velocity `7F` on, `01` flashing, `00` off |
| LED ring | CC `0x30 + n`, value: `0x40` only for the center bit (else 0) \| mode `<< 4` (0 dot, 1 boost/cut, 2 wrap, 3 spread) \| position 0 (off) or 1..11. The ring has 13 LEDs: the positions 1..11 light the middle 11 LEDs. The bit `0x40` (called the center LED in Mackie Control) is not one of them: on the X-Touch Extender it lights the two LEDs at the two ends of the ring together. |
| Meter | Channel pressure `D0`, value `n << 4 \| level`, level 0..14. The levels light these LEDs of the 8: 1–2 one, 3–4 two, 5–6 three, 7–8 four, 9–10 five, 11 six, 12–13 seven, 14 all eight (with the red one at the top). 0 lights none; so does 15, which the daemon never sends. The X-Touch Extender lets every level fall by itself, level 14 too: Mackie Control defines level 14 (`0x0E`) as an "overload" that stays lit until the host clears it, but the X-Touch Extender does not hold it. So the host must send a level again to hold it. |
| LCD text | `F0 00 00 66 15 12 <offset> <ASCII> F7`, offset `line * 56 + n * 7`, `line` 0 (top) or 1 (bottom). The daemon always sends the 7 characters of a strip, padded with spaces (on both sides for a line that `[device] lcd_top` or `lcd_bottom` centers, an odd space on the right), e.g. `F0 00 00 66 15 12 4D 48 65 6C 6C 6F 20 20 F7` for "Hello" on the bottom line of strip 4 (`n` 3). |
| Moves without a touch | `F0 00 00 66 15 0C <01 on, 00 off> F7` ("touchless movable faders" of Mackie Control). On, the X-Touch Extender reports a fader that moves without a touch; off, it reports a fader only while its touch sensor feels a finger, so a fader with a dead sensor reports nothing. Ours had it on. The daemon sends `01` at every connect: `touchless_faders` and the watch for broken sensors need those moves. |
| LCD colors | `F0 00 00 66 15 72 <8 colors> F7` (a Behringer extension, works in MC mode): 0 black (the backlight is off), 1 red, 2 green, 3 yellow, 4 blue, 5 magenta, 6 cyan, 7 white. The picture at the top shows the same colors in another order. |

**Pacing:** the X-Touch Extender loses the end of a burst that is too large. Measured (2026-12-08): 921 bytes at
once (all strips dark, then the start of the test of the control surface) lost the colors and texts of strips 6 to 8; the same
messages with 3 ms after each SysEx all arrived. A burst of about 460 bytes arrived whole. So the daemon sends up to
384 bytes at once, then 4000 bytes a second, and a newer message for the same LCD line, the colors, a fader, an LED, a
ring or a meter replaces an older one that still waits (`hardware/pacing.py`). The virtual device is not paced.

The codec is in
[`hardware/protocol.py`](https://github.com/markusressel/xtouch-daemon/blob/main/src/xtouch_daemon/hardware/protocol.py): pure
functions that decode the messages of the X-Touch Extender into events and build the messages that drive it.

Messages the daemon does not use are not lost: `xtouch-daemon test` prints them (`unknown message: ...`), and the
daemon logs them at debug level (`xtouch-daemon run -l debug`). They show what the X-Touch Extender sends that differs from the
table above, e.g. a touch that is not the usual note.

See [Troubleshooting](../guides/troubleshooting.md) for problems with the X-Touch Extender.
