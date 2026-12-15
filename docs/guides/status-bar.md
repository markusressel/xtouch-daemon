# Status bar

A status bar is the strip of text at the edge of your desktop that shows the time, the battery, the volume and so
on, e.g. [polybar](https://github.com/polybar/polybar), [Waybar](https://github.com/Alexays/Waybar) or i3blocks.
This page puts a [channel](../configuration/channels/index.md) of the control surface (something a strip
controls, e.g. your headphones or Firefox) into your bar: the bar shows what the channel's LCD shows, e.g.
`Phones 60%`, and changes the moment you move the fader or press Select. A click in the bar switches the output, and
the scroll wheel changes the volume.

The examples use the channel `out` from [Choices](../configuration/channels/devices.md#choices): one strip for your
headphones (`Phones`), your speakers (`Speaker`) and your Bluetooth headphones (`Buds`). Put the id of your own
channel where they say `out`. `xtouch-daemon channel` lists the ids.

## Show the channel

`xtouch-daemon channel out --watch` prints a line with the channel's name and volume, and a new line each time
either changes:

```
$ xtouch-daemon channel out --watch
Phones 60%
Phones 55%
Speakers 55%
Speakers 55% muted
```

The name is the label of the LCD, or its long label where you gave one. The LCD has room for 7 characters, the bar
for more: `long_label = "Speakers"` on the choice `Speaker` makes the bar say `Speakers`. See
[Long labels](../configuration/channels/index.md#long-labels).

It keeps running until the bar stops it. While the daemon doesn't run, it prints an empty line, so the bar shows
nothing instead of an old volume. It finds the daemon again by itself when it starts.

`--format` picks what the line says. `{long_label}` is the name, `{label}` the top line of the LCD, `{volume}` the
volume in percent, and `{muted}` the word `muted` while the channel is muted:

```
$ xtouch-daemon channel out --watch --format '{long_label} {volume}% {muted}'
Phones 60%
```

The other fields, e.g. `{boost}` or the value of a `custom` channel, are in the reference of
[`channel`](../reference/commands.md#channel).

## A polybar module

This module shows the channel, switches between your headphones with a left click, picks the speakers with a right
click, mutes with a middle click, and changes the volume with the scroll wheel:

```ini
[module/xtouch-out]
type = custom/script
exec = xtouch-daemon channel out --watch
tail = true
click-left = xtouch-daemon channel out choose --toggle Phones,Buds
click-right = xtouch-daemon channel out choose Speaker
click-middle = xtouch-daemon channel out mute
scroll-up = xtouch-daemon channel out volume +5
scroll-down = xtouch-daemon channel out volume -5
```

- `tail = true` tells polybar that `exec` keeps running and that each line it prints is the new text.
- `choose --toggle Phones,Buds` steps through the choices you name, as Select does on the strip.
- `mute` alone toggles Mute, and `volume +5` raises the volume by 5 points, within the range of the fader.

Add `xtouch-out` to `modules-left`, `modules-center` or `modules-right` of your bar, and restart polybar.

The same works for any channel: an application (`--format '{long_label} {volume}%'` shows e.g. `Firefox 40%`), your
microphone, or a `custom` channel such as the brightness of a screen (`--format '{value_text}'` shows e.g. `72%`).

## Other bars

Any bar that runs a command and shows each line it prints works the same way:

- Waybar: a `custom` module with `"exec": "xtouch-daemon channel out --watch"` and no `interval`, and the commands of
  the polybar module above as `on-click`, `on-click-right`, `on-click-middle`, `on-scroll-up` and `on-scroll-down`.
- i3blocks: a block with `command=xtouch-daemon channel out --watch` and `interval=persist`.

The commands that change the channel, and what each one prints, are in the reference of
[`channel`](../reference/commands.md#channel).
