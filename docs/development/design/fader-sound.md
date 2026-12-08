# Design: the sound of the motor faders

Status: measured on 2026-12-08; the results are built into the glide (`FADER_SNAP`, `[faders] ease_in`,
`[faders] bottom_clearance`). How the
glide works: [Fader motion](../../reference/hardware.md#fader-motion).

A motor fader of the X-Touch Extender makes noise while it moves. Some of it comes from the hardware, some from how the
daemon drives the motor. To tell them apart, we recorded the faders with a microphone while a script moved them in
different ways, and measured the clicks and the noise. This page keeps the method, the numbers and what we concluded,
so that a later change to the glide can be checked against them.

## Setup

- **Microphone:** a ReSpeaker 4 Mic Array, about 10 to 20 cm above the middle of the strips, at the same distance from
  all of them, in a quiet room. Recorded with `pw-record` from its raw ALSA node (`pro-input-0`, 6 channels at
  16 kHz). Only channels 0 and 1 carry a signal. We measured channel 1 and checked every result on channel 0: they
  agree. The processed channel of the array (`respeaker_beamformed`) is not suitable: its automatic gain and noise
  suppression would flatten the clicks.
- **Driving the faders:** the daemon was stopped, and a script wrote to the raw MIDI device of the X-Touch Extender
  directly. It moved the faders with the daemon's own `glide_step()` (or a copy of it with the variant under test),
  with `glide` at 100 ms and a new position every 10 ms, as the daemon does. The LCDs showed the variant, and the
  strip that moved lit white.
- **Timing:** the script logged the start and the stop of every move. A hard jump of strip 1 at the beginning served
  as a marker to line the log up with the recording (the offset came out at a few milliseconds).
- **Strips against variants:** strips differ in how loud they are. So each round gave every strip a different variant
  (a Latin square), and every variant ran on several strips.

## What was measured

The recording was high-passed at 300 Hz (the hum of the room and the motor's low rumble out) and cut into 5 ms frames.

- **Click:** a frame at least 8 dB louder than the median of the 80 ms around it. That is a short knock, not the even
  noise of a moving motor. The tables give the share of moves with a click, and the median height of the highest
  frame.
- **Peak level:** the loudest frame in a window, in dB above the background before the move.
- **Noise while moving:** the mean level between the start and the stop of a move, in dB above the background.

The windows: a start from 20 ms before to 80 ms after the first position was sent; a stop from 40 ms before to 400 ms
after the target was sent; a turn as given with each test.

## Test 1: ease-in and the snap

Each variant ran on all 8 strips, 4 moves each: up from the bottom to 80 %, down to 30 %, up to 55 %, down to the
bottom. Variants: ease-in 0 (the glide as it was), 30, 50, 75, 100 and 150 ms, all with the old snap of 48 steps;
ease-in 60 ms with a snap of 4 steps; and a hard jump without any glide.

| Variant | Click at the start from the bottom | Click at a turn | Click at the stop | Noise while moving |
|---|---|---|---|---|
| ease-in 0, snap 48 (before) | 56 % | 0 % | 22 % | +5.9 dB |
| ease-in 30 | 81 % | 0 % | 25 % | +7.5 dB |
| ease-in 50 | 62 % | 0 % | 19 % | +6.9 dB |
| ease-in 75 | 75 % | 0 % | 19 % | +7.6 dB |
| ease-in 100 | 81 % | 0 % | 22 % | +7.9 dB |
| ease-in 150 | 81 % | 0 % | 22 % | +8.3 dB |
| **ease-in 60, snap 4** | 75 % | 6 % | **3 %** | +7.5 dB |
| hard jump | 94 % | 81 % | 88 % | – |

The peak level in the first 120 ms of a turn, by ease-in: 14.1 dB at 0, 13.8 at 50, 12.7 at 75, 12.0 at 100 and 5.8
at 150.

What it showed:

- **The click at the stop came from the daemon.** The glide snapped the fader to its target once it was within 48
  steps (0.3 %), and that last jump made the motor click in about a fifth of the moves. Snapping within 4 steps made
  it rare. `FADER_SNAP` is 4 since.
- **The click at the start from the bottom is the hardware's.** It came with every variant, the hard jump included,
  and the ease-in didn't change it. A fader that rests at the bottom sits against its end stop; leaving it knocks.
- **An ease-in makes the start softer, not quieter overall.** The first 120 ms of a move get quieter the longer the
  ease-in. But a fader that starts later has to catch up: it moves faster in the middle, and the noise while moving
  rises by 1 to 2 dB. By ear, 50 to 75 ms sounded best, and 150 ms worse.

Noise while moving, by strip (all variants but the jump):

| Strip | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|
| Noise while moving | +10.0 dB | +6.0 dB | +6.7 dB | +5.4 dB | +6.2 dB | +5.2 dB | +11.8 dB | +15.2 dB |

Strips 7, 8 and 1 rattle with every curve, so that is their mechanics (play of the slider on its rail, the belt or
the motor), not the glide. The later tests left strips 7 and 8 out.

## Test 2: a turn while the fader moves

A fader glided from the bottom towards 80 %, and the target changed to 20 % on the way: after 60 ms, at high speed,
or after 250 ms, when it had practically arrived. With ease-in 0, 50 and 100 ms, 5 times each, on strips 2 to 6. The
window: from 20 ms before to 250 ms after the target changed.

| Turn | Ease-in | Click at the turn | Peak level at the turn |
|---|---|---|---|
| at high speed | 0 ms | 60 % | +18.8 dB |
| | **50 ms** | **0 %** | **+11.5 dB** |
| | 100 ms | 60 % | +15.9 dB |
| almost arrived | 0 ms | 60 % | +22.2 dB |
| | 50 ms | 80 % | +19.4 dB |
| | 100 ms | 100 % | +25.8 dB |

At high speed, 50 ms takes the click out of the turn and makes it about 7 dB quieter. 100 ms is too long: the spring
falls behind and then pulls harder. A fader that had practically arrived clicked at the turn with every ease-in. The
stops stayed quiet (+2.8 dB).

## Test 3: a turn right after arriving

To see whether the motor still settles after a stop, a fader glided from 20 % to 70 %, waited 0, 50, 100, 200 or
400 ms after it arrived, and glided back to 20 %, with ease-in 50 ms; and once more without a wait, with ease-in
150 ms. 10 times each, on strips 2 to 6. The window: from 10 ms before to 200 ms after the turn.

| Wait after arriving | Ease-in | Click at the turn | Peak level at the turn |
|---|---|---|---|
| 0 ms | 50 ms | 70 % | +18.9 dB |
| 0 ms | 150 ms | 100 % | +20.5 dB |
| 50 ms | 50 ms | 80 % | +22.4 dB |
| 100 ms | 50 ms | 70 % | +21.1 dB |
| 200 ms | 50 ms | 70 % | +19.8 dB |
| 400 ms | 50 ms | 70 % | +19.6 dB |

A wait doesn't help, so the motor isn't still settling. A longer ease-in makes it worse. The share of clicks can't be
compared with the 0 % of turns in test 1: this window is longer and catches more of the motor starting up.

## Test 4: resting above the bottom

Test 1 showed a knock when a fader leaves the bottom. To see whether the end stop causes it, faders rested at 0, 0.5,
1, 2 or 3 % of the travel (for 1.5 s and more), glided to 50 % and slowly back (`slow_glide`, 300 ms). 10 times
each, on strips 2 to 6, with ease-in 50 ms and a snap of 4 steps. The windows are those of test 1.

| Rest position | Click when leaving | Peak level when leaving | Click when arriving |
|---|---|---|---|
| 0 % | 70 % | +19.4 dB | 0 % |
| 0.5 % | 80 % | +19.9 dB | 0 % |
| 1 % | 60 % | +15.2 dB | 0 % |
| **2 %** | **0 %** | **+9.5 dB** | 0 % |
| 3 % | 0 % | +9.7 dB | 0 % |

The end stop causes the knock: from 2 % above it, a fader leaves without a click and about 10 dB more quietly. 1 % is
not enough. On channel 0, 2 % had no click either, 3 % had 3 in 10. Arriving at the rest position clicked in no case.
So `[faders] bottom_clearance` is 2 % by default.

## Test 5: resting below the top

The same as test 4 at the other end: rest at 100, 99.5, 99, 98 or 97 %, glide to 50 % and back.

| Rest position | Click when leaving | Peak level when leaving | Click when arriving |
|---|---|---|---|
| 100 % | 90 % | +19.5 dB | 0 % |
| 99.5 % | 90 % | +18.4 dB | 0 % |
| 99 % | 80 % | +19.5 dB | 10 % |
| 98 % | 40 % | +16.4 dB | 0 % |
| 97 % | 70 % | +18.4 dB | 10 % |

No clearance helps at the top: 97 % clicks as often as 100 %. The 40 % at 98 % didn't show on channel 0 (80 %), so it
is chance. A fader that starts downwards from rest seems to click wherever it starts. There is no top clearance.

## Test 6: rubber feet

Rubber feet under the X-Touch Extender, to keep the desk from sounding along. All 8 strips moved as in test 1, 4
times each, with the glide as built (ease-in 50 ms, snap 4 steps), and were compared with the moves of test 1 that
used a similar curve (ease-in 50, 60 and 75 ms). The microphone stood about where it did, the background was the
same (-87.6 against -87.2 dBFS).

| Noise while moving | Strips 2 to 6 | Strip 1 | Strip 7 | Strip 8 |
|---|---|---|---|---|
| 60 to 300 Hz, before | +3.3 dB | +3.8 dB | +2.4 dB | +2.5 dB |
| 60 to 300 Hz, with feet | +1.5 dB | +2.1 dB | +1.4 dB | +2.0 dB |
| above 300 Hz, before | +6.0 dB | +9.9 dB | +11.8 dB | +15.2 dB |
| above 300 Hz, with feet | +5.4 dB | +10.6 dB | +12.7 dB | +14.7 dB |

The feet take about 2 dB of the low rumble out, on every strip: that is the desk. They don't change the rattle of
strips 1, 7 and 8, which is above 300 Hz and stays 5 to 9 dB louder than the other strips: it comes from those
faders themselves.

## Conclusions

- `FADER_SNAP` is 4 steps (was 48): the stop no longer clicks in a fifth of the moves.
- `[faders] ease_in` is 50 ms by default: a softer start, and no click when a fader turns around at speed. Longer
  ease-ins make the fader louder in the middle and at turns.
- `[faders] bottom_clearance` is 2 % by default: a fader at volume 0 rests above its end stop and leaves it without
  the knock.
- Rubber feet under the X-Touch Extender take about 2 dB of low rumble out; the rattle of single strips stays.
- What the glide can't change: a start downwards from rest, a turn from rest or right after arriving (about 70 %
  click with any curve or wait), and the rattle of single strips.

## Open questions

- Why a start downwards clicks wherever it starts, and a start upwards (from 2 % on) doesn't.
- Test 1 had 32 moves per variant, tests 2 and 3 only 5 and 10 per combination: enough for the big differences, not
  for small ones.
