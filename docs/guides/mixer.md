# Mixer

The mixer is a window with the volume of everything that makes or takes sound on your computer: each application that
plays or records, your headphones and speakers, your microphone. It works like pavucontrol. Each of them is a row with
its name, a volume bar, a meter and a few buttons.

The daemon is the program in the background that drives the control surface. Its
[channels](../configuration/channels/index.md) are what your configuration puts on the strips of the control surface,
e.g. your browsers or your headphones. While the daemon runs, the mixer also shows these channels and which strip of the
control surface shows what.

![The mixer with the daemon running: the channels, the applications, the recording and the outputs, with the details of the headphones open](../images/xtouch-mixer.png)

## Start it

Start "X-Touch Extender Mixer" from the menu of your desktop, or run `xtouch-mixer` in a terminal. The mixer is
installed together with the [GUI](gui.md) (the editor of your configuration, a window of its own):

- On Arch Linux, install the package `xtouch-daemon-gui-bin`.
- From the source, install the extra `gui` (see [Install](../getting-started/install.md#the-gui)).

The GUI opens the mixer with *View > Mixer*, and the mixer opens the GUI with the gear at the bottom right.

The mixer needs no running daemon and no control surface: on a laptop it is a mixer of its own. It needs PipeWire with
`pipewire-pulse`, `pw-record` for its meters, and `pw-metadata` for the entry "Default" of the dropdowns. All three
come with PipeWire; on Arch Linux, `pw-record` is in the package `pipewire-audio`. The command `xtouch-daemon mixer` starts the same window.

## The rows

The rows stand one under the other in sections; the wheel scrolls them. Each section starts with its name and the number
of its rows:

- **Channels**: the channels of your configuration (what the strips of the control surface control), only while the
  daemon runs. The rows a channel controls stand under it, and the other sections hold the rest: Playback and
  Recording keep their names. While a control surface is connected, the others become "Other outputs" and "Other
  inputs" (see [Channels from the daemon](#channels-from-the-daemon)).
- **Playback**: the applications that play sound. A notification sound doesn't get a row: it is gone in a moment.
- **Recording**: the applications that record, e.g. a voice chat that hears your microphone.
- **Outputs**: your headphones, speakers and other outputs.
- **Inputs**: your microphones and other inputs.
- **Sound cards**: each sound card with its profile, which decides the outputs and inputs it has (see
  [Sound cards](#sound-cards)).

Click the heading of a section to fold it: its rows go, and the heading keeps the number of its rows and says in one
line what it holds, e.g. "Firefox, Spotify" for Playback, or "Default: Headphones" for Outputs. Click it again to show
the rows. With the keyboard, Tab moves to a heading and Space or Enter folds it. The mixer remembers which sections are
folded.

### An application that stops

When an application stops playing, its row stays a while, so it doesn't jump out of the list. A browser, for example,
ends the sound of a paused video a few seconds after the pause. The row of such an application is dim. A badge
beside its name says why it stays and how long, e.g. "Ended · 8 s". The badge is a bar filled in the color of the row,
and the fill shrinks until the row goes:

- While the control surface keeps the application, its row stays. A paused media player keeps it (you paused a video
  or a song): its badge says "Paused" and stays full. The `hold` of its pool keeps it for some seconds after it
  stopped.
- When nothing keeps it any more, the row stays 10 more seconds, then it goes.

The volume bar and Mute of such a row still work: the application gets them when it plays again. When you change the
volume or Mute of such a row, its time starts again from the beginning.

A row has, from the left:

- **A colored bar**: without the daemon, its color says the section: cyan for an application that plays, magenta for
  one that records, blue for an output, red for an input. While the daemon runs, a row that one of your channels
  controls has the color of that
  channel instead: if your configuration has a blue channel `browser` for Firefox (see [Application
  channels](../configuration/channels/applications.md)), the bar of Firefox is blue. A dim bar and name mean that no
  sound flows: the application paused, or the output sleeps.
- **The icon** of an application: a click plays or pauses its media player, as the play and pause button of the
  player does, e.g. a video in your browser. A paused row, whose badge says "Paused", plays again. An application
  without a media player (most games) says so over the rows.
- **The name**, and under it what plays ("Daft Punk – Veridis Quo"), or "Default" and the port of an output.
- **The volume bar**, filled in a softer shade of the color of the row up to the volume, with small ticks every 25 %
  and a line across it at 100 %. Above 100 % PipeWire amplifies the sound, up to 150 %, and the fill is brighter
  there; the settings can end the bars at 100 % (see [The view](#the-view)). The bars of a channel and the rows under
  it share one scale, as do the rows of a section such as Other outputs: the scale goes as far as the bar that goes
  furthest, so the line at 100 % stands at the same place in all of them. A bar that ends earlier, e.g. a channel
  whose fader ends at 100 % (its `max_volume`), goes on as a thin line it doesn't take. How to change the volume is
  below.
- **The meter**: the 8 [LEDs](../configuration/strip/leds.md) of a strip of the control surface, stacked from the
  bottom: 4 green, 3 orange, and the red clip LED on top. It shows the level of what you hear from the row, after its
  volume and Mute. The level isn't the volume: a loud song lights orange LEDs even at a volume of 50 %, and the red LED lights only when
  the sound clips. The loudest LED stays lit for a second. While the daemon runs, the meter calms the flicker of
  music as the control surface does, by [`meter_smoothing`](../configuration/behavior.md#meter-smoothing).
- **The volume** in percent, and under it in decibels (dB): 0.0 dB at 100 %, −∞ dB at 0 %.
- **Mute**: the speaker (or microphone) turns red while muted.
- **Default**, on an output or input: the check turns green while new sound goes there; click it to make it the default.
- **The dropdown** of an application: the output it plays to. Its first entry, e.g. "Default · Headphones", lets the
  application follow the default output: when you make your speakers the default, it moves there. Any other entry pins
  the application to that output: it stays there when the default changes, and a pin stands before the name. Picking
  the output that is the default now by its name pins the application too, unlike "Default · …". Pick "Default" to let it follow the default again. A recording has the input it
  records, with "Default" for the default input. Without `pw-metadata`, the dropdown has no "Default", and it works
  as in pavucontrol: picking the output that is the default makes the application follow the default, instead of
  pinning it.
- **The tag**: the number of the strip of the control surface that shows the same thing at the moment, in the color of
  its LCD, while the daemon runs.
- **The arrow** at the end opens the details of the row (a click on the name does too):
    - the volume in decibels;
    - the format of its sound, e.g. "Stereo · 48 kHz · 32-bit float" (the tooltip says it as `pactl` does: `2ch 48000Hz
      F32LE`);
    - its sound channels (left and right of stereo sound, more for surround sound) in the line "Channels", with a
      lock. Locked, a bar sets the balance between left and right (a bar like the volume, with its
      tallest tick in the middle). Click the lock to unlock them: a volume bar for each channel, named by where it
      plays ("Front left", "Front right"), with its volume in percent. The volume bar of the row then moves all the
      channels together and keeps how they differ. The mixer remembers the lock per application and per output or
      input;
    - the port (headphones or line out) and the profile of the sound card (analog, digital, a Bluetooth codec);
    - the boost of an output or input, see [below](#a-boost-for-a-quiet-output).

To change a volume with the mouse:

- **Drag** the bar anywhere: the volume moves by as much as the mouse moves, so a click alone changes nothing. Near 100
  % it snaps to 100 %. Hold Shift for a drag five times finer, without the snap.
- **Turn the wheel** over the bar: 5 % per step, 1 % with Shift. Elsewhere in the window the wheel scrolls.
- **Double-click** the bar to set 100 %.

With the keyboard, Tab moves to a bar. The arrow keys step it by 5 % (1 % with Shift), Page Up and Page Down by 10 %,
Home sets 0 % and End 100 %. The tooltip of a bar says the volume in percent and decibels.

In a window narrower than about 640 pixels, a row takes two lines: the volume bar goes under the name, and the dropdown
goes into the details.

To move an application to another output, drag its name onto the row of that output: that pins it there. A recording
moves to another input the same way.

### A boost for a quiet output

Your speakers may be much quieter than your headphones at the same volume. The details of an output or input (also
those of a choice of a channel) have a
**Boost** box: the decibels (dB) that the sound device gets louder, from 0 (no boost) to 20, with a limiter that keeps
the loud peaks from clipping. Set your speakers to 10, and they play louder at every volume.
The row keeps its volume bar: the daemon converts the volume, so the loudness doesn't jump.

The mixer saves the boost in [`[boost]`](../configuration/behavior.md#boost) of the daemon's configuration file, half a
second after your last click, and keeps the comments of the file. It writes the node name of the sound device as the
key. If a key with a wildcard, e.g. `"bluez_output.*"`, names this sound device and no other one that is there, the
mixer changes that key instead. Without the daemon, the mixer still saves the boost, and the details say that it
applies while the daemon runs.

### Sound cards

The last section, Sound cards, stands apart from the volumes, under a line across the list. It has a row per sound card:
its name, the outputs and inputs it has now, and its profile in a dropdown, e.g. "Analog Stereo Duplex" or "Digital
Stereo (HDMI) Output". Choose another profile to switch the card: its outputs and inputs in the sections above change
with it. The section also has the cards that have no output or input at the moment, e.g. the HDMI card of your graphics
card while its profile is "Off". The cards built into the computer come first, then USB cards, then Bluetooth
headphones, each by name.

## Channels from the daemon

While the daemon runs, the mixer shows more:

- **The tag** of each row that a strip of the control surface shows: its number, in the color of its LCD. The LCDs of
  the control surface tell what the strips show; the tags find their rows in the mixer. While no control surface is
  connected, the rows have no tags.
- **The section Channels**: a row per channel of your configuration, with the volume of the channel. Under each channel
  stand the rows it controls, indented, with a thin line from the channel: first the applications that play, then
  those that record, then its output or input. A channel with choices, e.g. `main_output` with Phones, Speaker and
  Buds, has a row per choice under it, in the order of its choices. Each is a full row with a volume bar:
    - The choice it controls now says "Active", with the volume and meter of its output.
    - Another choice whose output is there (Buds that are connected) says "Not active", with the live volume and meter
      of that output: something may play there directly.
    - A sound card plays through its analog jack (Phones) or its digital output (Speaker), never both at once; its
      profile, a setting of the card, says which. So while the card plays Phones, the output of Speaker isn't there.
      Such a choice says "Not active", with the volume its output had last. A volume you set there goes to the output
      when the card switches to its profile.
    - Speakers and a headphone jack can be two choices of one output (see [Speakers and headphone
      jack](../configuration/channels/devices.md#speakers-and-headphone-jack)). Only the one that plays has a volume
      bar; click the check of the other one to switch to it.
    - A choice whose output isn't connected (Buds that are switched off) says so; its volume bar is off.

    The check of a choice that isn't active switches the channel to it, as Select does on the control surface. A
    recording stands under the channel of the same application's playback, e.g. Discord's microphone under your `apps`
    channel `voip`. It stands there so you see it next to its application, but the volume bar of the channel doesn't
    change it: the recording keeps its own volume bar. A row stands under one channel only.
- **A channel with a single output or input** is one row, because the channel and the row under it would show the same
  volume twice. For example, a channel `out` without a `device` controls the default output: its row has the name of
  the channel, and under it the name of the output and "Default". Its details are those of the output.
- **Playback, Recording, Other outputs, Other inputs**: the rows that no channel controls. An application that
  the control surface shows anyway, e.g. on an [`auto`](../configuration/slots.md) strip, has a cyan bar. A grey bar
  says that no strip of the control surface handles the row yet. Except for Playback, these sections show only while
  they have a row, so "Recording" appears when an application starts to record. While no control surface is
  connected, e.g. on a laptop, the last two are called "Outputs" and "Inputs", and no bar is grey for want of a strip.
- **The chevron** of a channel folds the rows under it, or shows them again. The mixer remembers it per channel.
- **Rows that move**: a row glides from one place to another when it changes hands. For example, an `input` channel
  `mic` without a `device` controls the default input: when you make another microphone the default, the old one
  glides from Channels to Other inputs, and the new one glides to Channels and has the name `mic`.
- **The dropdown** of a channel with choices, e.g. `main_output` with Phones, Speaker and Buds, lists them. Pick one to
  switch to it, as Select does on the control surface. The strip of the control surface shows the new label at once.
  If the new choice
  needs another profile of the sound card (e.g. analog instead of digital), the daemon switches it, and your browser
  keeps playing. A choice that is not there (Buds are off) is dim.
- **Even loudness** in the details of an `apps` channel turns [even loudness](loudness.md) on and off, with its profile
  (`music`, `movies`, `speech`, `night`). A channel without `loudness` in the file gets `loudness = "on"` there when
  you turn it on, and the daemon loads it.
- **Custom channels** (see [Custom channels](../configuration/channels/custom.md)), e.g. a channel `screen_left` that
  sets the brightness of your left screen, have a cog for an icon and no rows under them: they play no sound. Their
  volume bar sets their value as their fader does, from its `min` (empty bar) to its `max` (full bar), and the value
  beside it and in the tooltip of the bar is written as its `format` says, e.g. `72%`, also while you drag. A custom
  channel shows no decibels: it plays no sound. The meter shows the level of its `meter`, if it has one. Its
  Mute, Solo, Rec and Select are buttons of the row, but only those with a `press`, named by their `label` if they
  have one. A click does what a press on the control surface does, and a button lights while its LED does.

A channel's volume, Mute and choices in the mixer act through the daemon, as the fader and buttons of its strip on the
control surface do. So the control surface and Home Assistant follow. After you install the mixer, restart the daemon once
with `systemctl --user restart xtouch-daemon`: the daemon that runs is still the old version, which tells the mixer
no volumes. (A change of your configuration needs no restart; an update of the program does.) Until then, the volume
bars of its channels are dim (their tooltip says why), and only their choices work: neither their volume nor their
Mute. The rows of the other sections change the sound server directly, and the daemon follows them, as it follows
pavucontrol.

While even loudness is on for a channel, its applications play through a filter of the daemon, which evens out their
loudness. The rows of these applications say "Even loudness" instead of an output, and they can't be moved until you
turn even loudness off on that channel.

## How rows look

- **In use**: something plays or records, or the output a channel plays to now. Its name is bright and its volume
  bar is filled in the soft shade of its color.
- **Not in use**: nothing plays or records, or a choice that isn't active. Its name is grey and its volume bar nearly
  grey; it works all the same.
- **Out of reach**: an output that isn't connected. Its name and color bar are faint, and its volume bar is off.

A channel is in use while one of the rows under it is: the `browser` channel while the browser plays, the `mic`
channel while an application records your microphone. An output channel is also in use while it is the default
output. A microphone that nothing records is not in use, even as the default input.

A muted row has a red speaker, and a row that stays after its sound ended has a badge (see above).

## Related rows

Rest the mouse on the color bar at the left of a row, or on the number of its strip, and the rows related to it stay
bright while the others dim:

- On a channel: the rows under it.
- On an application: its channel with the channel's other rows, and the output it plays to (the input it records).
- On an output or input: its channel, and the applications that play to it or record it.

The rows dim only after the mouse rests on a row for a moment, so a mouse that crosses the list doesn't make them
flicker. Nothing dims while you drag a volume or a name.

## The view

Buttons at the right of the bar at the bottom change the view; the mixer remembers them:

- **The meters**: switched off, the mixer captures no sound at all. Switched on, it measures the level of the rows in
  view. A meter never wakes a sound device: it shows a level only while an application plays or records there anyway. So
  it doesn't keep Bluetooth headphones awake, and it doesn't light the microphone indicator of the desktop.
- **The zoom** (Ctrl++, Ctrl+−, Ctrl+0 for 100 %): the size of everything in the window. It is the zoom of the GUI too:
  at a new zoom the window closes and opens again, and the GUI takes the zoom when it starts next.
- **Compact** (Ctrl+M): low rows on one line, without the second line of the names and without the decibels (the tooltip
  of the bar says them); in a narrow window also without the volume in percent. The compact window keeps its own
  size, so it stays small in a corner while the full window stays big.
- **On top** (Ctrl+T): the window stays over the other windows, e.g. small in a corner of a laptop's screen.
- **Settings** (F1), the button before the gear:
    - **Volume above 100 %**, on at first: the bars of applications, outputs and inputs end at 150 %. Switched off,
      they end at 100 %, so a drag can't make the sound louder than it is. A volume that is above 100 % already
      stretches its bar to it instead of jumping down. The bar of a channel ends where the fader of its strip ends
      (its [`max_volume`](../configuration/channels/index.md#volume-range), else
      [`behavior.max_volume`](../configuration/behavior.md#behavior)), whatever the switch says.
    - **The keys** of the mixer: those of the window, of a volume bar, of a row and of a heading.

![The compact mixer](../images/xtouch-mixer-compact.png)
