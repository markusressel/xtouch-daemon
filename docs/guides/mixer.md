# Mixer

The mixer is a window with the volume of everything that makes or takes sound on your computer: each application that
plays or records, your headphones and speakers, your microphone. It works like pavucontrol. Each of them is a strip with
an LCD, a fader, a meter and buttons, drawn like a strip of the control surface (the X-Touch Extender on your desk).

The daemon is the program in the background that drives the control surface. Its
[channels](../configuration/channels/index.md) are what your configuration puts on the strips of the control surface,
e.g. your browsers or your headphones. While the daemon runs, the mixer also shows these channels and which strip of the
control surface shows what.

![The mixer with the daemon running: the control surface on top, the channels, the applications, the recording and the outputs below](../images/xtouch-mixer.png)

## Start it

Start "X-Touch Extender Mixer" from the menu of your desktop, or run `xtouch-mixer` in a terminal. The mixer is
installed together with the [GUI](gui.md) (the editor of your configuration, a window of its own):

- On Arch Linux, install the package `xtouch-daemon-gui-bin`.
- From the source, install the extra `gui` (see [Install](../getting-started/install.md#the-gui)).

The GUI opens the mixer with *View > Mixer*, and the mixer opens the GUI with the gear at the top right.

The mixer needs no running daemon and no control surface: on a laptop it is a mixer of its own. It needs PipeWire with
`pipewire-pulse`, and `pw-record` for its meters. The command `xtouch-daemon mixer` starts the same window.

## The strips

Each strip is a row, and the rows stand one under the other in sections; the wheel scrolls them. Each section starts
with its name and the number of its strips:

- **Channels**: the channels of your configuration (what the strips of the control surface control), only while the
  daemon runs (see [Channels from the daemon](#channels-from-the-daemon)).
- **Playback**: the applications that play sound. A notification sound doesn't get a strip: it is gone in a moment.
- **Recording**: the applications that record, e.g. a voice chat that hears your microphone.
- **Outputs**: your headphones, speakers and other outputs.
- **Inputs**: your microphones and other inputs.

The buttons in the bar at the top show or hide each section. The mixer remembers them.

A strip has, from the left:

- **The LCD**: the name, and under it what plays ("Daft Punk – Veridis Quo") or "muted". The name of an output or input
  may take both lines. Its color says the section: cyan for an application that plays, magenta for one that records,
  blue for an output, red for an input. While the daemon runs, a strip that one of your channels controls has the color
  of that channel instead: if your configuration has a blue channel `browser` for Firefox (see [Application
  channels](../configuration/channels/applications.md)), the LCD of Firefox is blue. A dim LCD means that no sound
  flows: the application paused, or the output sleeps.
- **The encoder** (the knob) with its ring of [LEDs](../configuration/strip/leds.md): the balance between left and
  right. Turn it with the wheel, or drag it sideways; a double-click centers it. It stays dark for mono sound, which has
  no left and right.
- **The fader** with the meter along it, loud at the right. Drag the cap, or click the slot to jump there. Shift and the
  wheel step it by 2 % (the wheel alone scrolls), a double-click sets 100 %, the middle mouse button mutes. Above 100 %
  PipeWire amplifies the sound, up to 150 %. The meter has the 8 LEDs of the control surface, the red clip LED last. It
  shows what you hear from the strip, after its volume and Mute.
- **The volume** in percent; the tooltip of the fader adds the decibels.
- **MUTE**, red while muted.
- **The buttons** at the right. An application has a button with the name of the output it plays to: click it to pick
  another one. An output or input has **DEFAULT**, lit while new sound goes there; click it to make it the default.
  **PORT** picks the jack (headphones or line out), **CARD** the profile of the sound card (analog, digital, a Bluetooth
  codec).
- **The tag** at the end: the number of the strip of the control surface that shows the same thing at the moment, while
  the daemon runs.

To move an application to another output, drag its LCD onto the strip of that output. A recording moves to another input
the same way.

**The sound cards** button in the bar lists every sound card with its profile, also the cards whose outputs aren't there
in the profile they are in now.

## Channels from the daemon

While the daemon runs, the mixer shows more:

- **A picture of the control surface** over the strips: the LCD of each of its 8 strips as it shows at the moment, with
  its meter. Move the mouse over one, and the mixer's strip of the same thing lights up; click it to scroll that strip
  into view.
- **The section Channels**: a strip per channel of your configuration, with the volume of the channel. A channel with
  choices, e.g. `main_output` with Phones, Speaker and Buds, has a button per choice. Click one to switch to it, as
  Select does on the control surface. The strip of the control surface shows the new label at once. If the new choice
  needs another profile of the sound card (e.g. analog instead of digital), the daemon switches it, and your browser
  keeps playing. A choice that is not there (Buds are off) is dim.
- **LOUD** on a channel with [even loudness](loudness.md) turns it on and off; the button beside it picks its profile
  (`music`, `movies`, `speech`).
- **A colored frame** around a strip of the mixer while a strip of the control surface shows the same thing. The frame
  has the color of that strip's LCD, and the tag at the end has its number.

A channel's fader, Mute and buttons in the mixer act through the daemon, as the fader and buttons of its strip on the
control surface do. So the control surface and Home Assistant follow. A daemon that started before the mixer was
installed tells no volumes: its channels show what their strips of the control surface show, and only their choices work
until you restart the daemon. The strips of the other sections change the sound server directly, and the daemon follows
them, as it follows pavucontrol.

While even loudness is on for a channel, its applications play through a filter of the daemon, which evens out their
loudness. The strips of these applications say "Even loudness" instead of an output, and they can't be moved until you
turn LOUD off on that channel.

## The view

Buttons at the right of the bar change the view; the mixer remembers them:

- **The meters**: switched off, the mixer captures no sound at all. Switched on, it measures the level of the strips in
  view. A meter never wakes a sound device: it shows a level only while an application plays or records there anyway. So
  it doesn't keep Bluetooth headphones awake, and it doesn't light the microphone indicator of the desktop.
- **The zoom** (Ctrl++, Ctrl+−, Ctrl+0 for 100 %): the size of everything in the window. It is the zoom of the GUI too:
  a new zoom starts the window again, and the GUI takes it when it starts next.
- **Compact** (Ctrl+M): low strips with one line of the LCD, the fader with its meter, MUTE and the choices of channels,
  without the encoder, the volume in percent (the tooltip of the fader says it) and the buttons for outputs, DEFAULT,
  PORT and CARD. The compact window keeps its own size, so it stays small while the full window stays big.
- **On top** (Ctrl+T): the window stays over the other windows, e.g. small in a corner of a laptop's screen.

![The compact mixer](../images/xtouch-mixer-compact.png)
