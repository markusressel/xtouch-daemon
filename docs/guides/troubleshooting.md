# Troubleshooting

Start with the log and the state of the service:

```shell
systemctl --user status xtouch-daemon      # does the service run? (the last log lines)
journalctl --user -u xtouch-daemon -f      # the log
```

The GUI shows the same log in View → [Log](gui.md#log). It reads the log of the running daemon, so it also works for a
daemon that you started in a terminal.

A healthy start logs that the control surface connected (and, with a [broker](home-assistant.md), the MQTT connection). For
more detail, run the daemon in the foreground with debug messages (only one daemon can hold the control surface):

1. `systemctl --user stop xtouch-daemon`
2. `xtouch-daemon run -l debug` (stop it with Ctrl+C)
3. `systemctl --user start xtouch-daemon`

## Starting

**xtouch-daemon refuses to run as root.** It says `xtouch-daemon runs as your user, not as root: ...`, because the
commands of the configuration would run as root. Run it as your user, without `sudo`, e.g. as the systemd user service.
Only `schema`, `simulate`, `--help` and `--version` work as root. For several users on one machine, see
[Several users on one machine](../development/design/multiple-users.md).

**`other users can change ..., so the daemon does not use it`.** The group or others can change the configuration file
or its directory, so they could put a command into it. Remove that right, e.g. `chmod go-w
~/.config/xtouch-daemon/config.toml`. A file of another user is refused too. On a reload, the daemon logs the error and
keeps the configuration it runs.

**`other users can read ...`.** A warning: other users can read a file that holds a secret, e.g. `[mqtt] password_file`
or `[homeassistant] token_file`. The daemon still uses it. Close it with `chmod go-rw` and the path from the message.

## The control surface { #the-x-touch }

**The LCD shows `IP: 192.168.001.100 wait...`.** The X-Touch Extender is in a setup mode for the network and ignores USB. Switch
it to MC mode on USB in its setup menu, see [Getting started](../getting-started/first-steps.md#set-up-the-device).

**`... is it switched on, in MC mode on USB?`** The daemon (and `xtouch-daemon test`) can't find the sound card of the
control surface. The daemon keeps waiting and connects when the card appears. Check that the control surface is on and that
`/proc/asound/cards` lists it. If the card has another name, set `[device] name` to a part of that name.

**`can't open X-Touch-Ext (... Device or resource busy)`.** Another program has the control surface, e.g. a DAW or a MIDI tool.
Close it. While the daemon runs, `xtouch-daemon test` asks the daemon to run the test.

**`... Permission denied`.** Your user can't open the MIDI port in `/dev/snd`. Without a desktop session (SSH, headless),
add the user to the `audio` group (`sudo usermod -aG audio $USER`) and log in again. See
[Hardware](../reference/hardware.md#linux-access).

**A fader does not change the volume.** The daemon counts a move only while the control surface reports a touch, and the motor
pushes the fader back otherwise. `xtouch-daemon test` (or "Test the device" in the GUI) shows `touch` on the LCD while
you touch the fader; if it does not, the sensor is broken. Until you repair it,
[`touchless_faders`](../configuration/behavior.md#faders-without-a-touch-sensor) makes the fader work without it.

**A fader doesn't follow when the volume changes elsewhere.** Its touch sensor probably reports a touch that doesn't
end: the control surface doesn't move the motor of a touched fader, and nothing the daemon sends changes that. After
10 s the log says `Fader 7: its touch sensor has reported a touch for 10 s without a move`, and the window "Device" of
the GUI names the fader. Switch the control surface off and on: the sensor starts released. If it happens often, see
[Faders without a touch sensor](../configuration/behavior.md#faders-without-a-touch-sensor).

**A fader jumps on its first move after the daemon started.** The X-Touch Extender can't report where its faders are, so the
daemon assumes the bottom. If you moved a fader while the daemon did not run, the first move starts from the old
position. Nothing is broken. See [Hardware](../reference/hardware.md#motor-faders).

## Audio

The [mixer](mixer.md) shows every application that plays or records, the output or input it uses, and which strip
shows it. Open it first: it answers many of the questions below at a glance.

**The meters stay dark.** A meter moves only while something plays to the output or an application records from the
input: the meters never open a sound device themselves. Also check that `meters` of
[`[behavior]`](../configuration/behavior.md) is `true` and that the channel does not set `meter = false`. The meter of
muted applications and inputs stays dark even with `meter_point = "pre_fader"`: PipeWire gives no audio from
before their Mute (see [Meters](../configuration/channels/index.md#meters)).

**Streams don't follow when I select another output.** The sound server sends a stream (the audio of one application)
to the default output, and the Select button of an output strip makes that output the default. A stream that another
tool moved to a particular output (the per-stream menu of pavucontrol, `pactl move-sink-input`) stays there. In the
[mixer](mixer.md#the-rows), such an application has a pin before its name: pick the first entry of its dropdown,
"Default · …", to let it follow the default again.

**A strip shows `off`.** The sound device that the strip controls is not there, e.g. Bluetooth headphones that are
switched off. The strip comes back by itself. `xtouch-daemon list-devices` shows what is there.

**An [`apps` channel](../configuration/channels/applications.md) shows `idle`.** No stream of its applications is there. `xtouch-daemon list-apps` shows the applications that play, and which channel or
[slot](../configuration/slots.md) takes each one.

**Select does not start the application of `launch`.** The log of the daemon says why. Usually the program is not in
`PATH` (`can't launch ...`), no stream of it showed up within 15 s, or the strip already counts the application as
running (on an `apps` channel, any process whose name contains a `match` entry). The output of the application is in
`journalctl --user -u 'xtouch-launch-*'`. A graphical application needs `WAYLAND_DISPLAY` or `DISPLAY` in `systemctl
--user show-environment`; most desktops import them at login.

**A boost or a loudness filter keeps playing after the daemon stopped.** Each runs as a program of its own,
`pipewire -c <file>`, so the sound doesn't drop out when the daemon crashes; the next daemon takes it over. A stop of
the daemon (`systemctl --user stop xtouch-daemon`) ends them, a crash leaves them. With systemd each one is a unit:
`systemctl --user list-units 'xtouch-filter-*'` lists them, `systemctl --user stop 'xtouch-filter-*'` ends them
(their streams then fall back to another output). Without systemd, `pgrep -af 'pipewire -c'` shows them.

**An application lands on the wrong strip.** `xtouch-daemon list-apps` names the channel or slot that takes it. An
`apps` channel takes every application whose name or binary contains one of its `match` entries, so a short entry can
match more than you meant. `check-config` shows what the [presets](../configuration/presets.md) stand for.

## Configuration

**A slot shows something else than I expected.** With the daemon running, `xtouch-daemon why 3` says why slot 3 shows
what it shows, and `xtouch-daemon why browser` where the channel `browser` is, see [`why`](../reference/commands.md#why).
The inspector of the slot in the GUI shows the same.

**A change does not show on the control surface.** If the file has errors, the daemon logs them and keeps the old configuration:
run `xtouch-daemon check-config`. A start with errors in the file runs the
[last good configuration](../configuration/index.md#a-file-with-errors-at-the-start). A changed `[mqtt]` section needs `systemctl --user restart xtouch-daemon`. The
[GUI](gui.md#save-and-apply) tells whether the control surface runs the saved file.

<a id="no-display"></a>**A program works in a terminal, but not from the daemon.** For example, a `poll` with `xrandr`
lights an LED that should be dark, or a `run` with `xdotool` does nothing. The service starts with your login, often
before your desktop tells systemd its `DISPLAY` or `WAYLAND_DISPLAY`. The daemon and its programs then have no display.
Check it:

```shell
tr '\0' '\n' < /proc/$(systemctl --user show -p MainPID --value xtouch-daemon)/environ | grep DISPLAY
```

No output means no display. `systemctl --user restart xtouch-daemon` helps until the next login. To fix it for good,
start the service with your desktop session instead:

1. Run `systemctl --user edit xtouch-daemon` and write into the file it opens:

    ```ini
    [Unit]
    After=graphical-session.target

    [Install]
    WantedBy=
    WantedBy=graphical-session.target
    ```

2. Run `systemctl --user reenable xtouch-daemon`.

This needs a desktop that starts `graphical-session.target`, as GNOME and KDE Plasma do. Check it with
`systemctl --user is-active graphical-session.target` while you are logged in. Without it, the service no longer starts
by itself. In i3 or Sway, start a target of your own that `BindsTo=graphical-session.target`, after
`systemctl --user import-environment DISPLAY WAYLAND_DISPLAY`.

## Home Assistant

**The entities are unavailable.** They are available only while the daemon runs and the control surface is connected. Check the
broker settings in `[mqtt]` and the log; the popover of the service pill in the GUI shows how the connection is doing,
and Settings, Home Assistant has "Test connection".

**The second line of a strip shows `offline`.** The strip takes its text from Home Assistant, and the daemon can't
reach it (the MQTT broker or Home Assistant). It tries again by itself. (`off` is a different state: the sound device
is missing.)

## Voice chat

**"waiting for Mumble", or nobody on the strips.** See [Mumble](mumble.md#troubleshooting) or
[TeamSpeak](teamspeak.md#troubleshooting): the plugin must be enabled in the client, and people need free slots, see
[People](../configuration/channels/people.md).

## GUI

**`xtouch-daemon gui` says how to install it.** The GUI is an extra (`xtouch-daemon[gui]`, or `xtouch-daemon-gui-bin` on
Arch), see [Install](../getting-started/install.md).

**The service pill says "unavailable".** The GUI can't ask systemd about the user service, e.g. without a systemd user
session (SSH, a container); the tooltip says why. The GUI still edits the file, and "Try without a device" needs no
daemon. (A daemon you started in a terminal shows "running elsewhere".)

**The pill says "Not on the device yet" after a save.** The daemon did not take the file; its log says why (View → Log
in the GUI, or `journalctl --user -u xtouch-daemon`).

**Next:** [Commands](../reference/commands.md), [Hardware and protocol](../reference/hardware.md).
