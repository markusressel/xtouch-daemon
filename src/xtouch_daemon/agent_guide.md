# xtouch-daemon: a guide for coding agents

xtouch-daemon drives a control surface (a Behringer X-Touch Extender: 8 strips, each with a motor fader, an encoder,
a small LCD, a meter and the buttons Rec, Solo, Mute and Select) as a mixer for PipeWire. You change what the strips
do by editing one TOML file. This guide is for an AI agent that does that for a user. It matches the installed
version of xtouch-daemon; `xtouch-daemon --version` prints it.

## The file

- The file is `~/.config/xtouch-daemon/config.toml`. The commands that read it take another one with `-c FILE`.
- `xtouch-daemon schema` prints the JSON Schema of every option, with its help text. Read the help of an option
  there before you use it; don't guess option names.
- The running daemon loads the file by itself a second or two after it changes. A file with errors is not taken:
  the daemon keeps running the configuration before.
- Without a file, the daemon runs the example configuration. `xtouch-daemon init-config` writes it to the file, to
  start from.
- Keep drafts and copies in the directory of the file, not in `/tmp`: the daemon and the commands refuse a file in
  a directory that other users can write to.

## The words

- A **channel** (`[channel.<id>]`) is something a strip can control. Its `type` is `output` (headphones,
  speakers), `input` (a microphone), `apps` (a group of applications, e.g. every browser), `person` (someone in the
  voice chat), `homeassistant` (entities in Home Assistant) or `custom` (each part runs a program of the user's).
- A **slot** is the place of one strip, numbered 1 to 8 from the left. `[slots]` gives each slot a list of
  candidates, best first: `2 = ["voip if call", "auto"]`. The slot shows the first candidate whose condition holds.
  A channel shows on one strip at a time.
- A **pool** hands out members to the slots that name it: `auto` (the next application that plays, and people),
  `apps` (applications only), `people` (the voice chat), `devices` (outputs without a channel), and pools of the
  user's own (`[pool.<id>]`).
- A **state** (`[state.<id>]`) is on or off, e.g. while a call runs or a game plays. A state with `mode = true` is a
  **mode**: one mode at a time, else `default`. Conditions in slots name states and modes, with `and`, `or`, `not`
  and `present`.
- **Presets** like `@browsers`, `@voip` or `@games` stand for lists of application names in `match` and `apps`.
  `xtouch-daemon presets` lists them with the names they stand for; `xtouch-daemon presets spotify` shows the
  presets that take Spotify. `list-apps` shows the presets of each application that plays.

## Before you edit: find out what is there

Run these first; all of them take `--json`:

| Command | What it tells |
|---|---|
| `xtouch-daemon check-config --live` | The channels and what each slot shows in each state, the mistakes of the file, and how the file fits this machine: outputs, inputs, cards and profiles it names that aren't there, and the sound devices and applications that no channel takes yet. |
| `xtouch-daemon list-devices` | The outputs and inputs with their node names (for `device`), the sound cards and their profiles. `--snippet` prints a channel for each, to paste. |
| `xtouch-daemon list-apps` | The applications that play now, their presets, and where each one goes. |
| `xtouch-daemon status` | What each strip of the control surface shows now, the mode, the states that are on, and whether the daemon runs the file as it is. |
| `xtouch-daemon why SLOT` | Why a slot (1 to 8) shows what it shows; `why CHANNEL` tells where a channel is and why. |

An output or input that isn't connected now (Bluetooth headphones that are off) is no mistake: tell the user, and
ask whether it should stay. `list-apps` shows only what plays now: to learn the name of an application, ask the user
to start it and play something, then run `list-apps` again.

If the file does what the user asks for already, don't change it: show them with `simulate` (below) that it does.

## Ask the user

Ask about what they do, not about options. A newcomer doesn't know the words above. Useful questions:

- Which outputs and inputs do you use: headphones, speakers, Bluetooth headphones, a microphone?
- Which applications do you want on a strip of their own: a browser, a music player, games, a voice chat?
- Do you use a voice chat (Mumble, TeamSpeak, Discord)? Should the people in a call get strips?
- Which strips should always show the same thing, and which may change with what runs?
- Should something change while you game, are in a call or watch a video?
- Do you use Home Assistant, and should strips control something there?

## Change the file safely

1. Copy the file next to itself first, e.g. `config.before.toml`. For a bigger change, edit a draft next to it
   (`config.draft.toml`): the daemon only loads `config.toml`.
2. Edit the draft (or the file). Change only what the user asked for, and keep their comments.
3. Check it: `xtouch-daemon check-config -c config.draft.toml --diff config.toml --live`. It fails on a mistake and
   names its place and line, often with what was likely meant. `--diff` lists the channels and the slots that
   change, and in which states. Show those changes to the user before the draft replaces the file.
4. Move the draft over the file. Then run `xtouch-daemon reload`: it waits until the daemon loaded the file and
   says whether the daemon runs it. Exit code 1 means the file has errors and the daemon runs the configuration
   before.
5. Verify with `xtouch-daemon status` or `xtouch-daemon why SLOT` that the strips show what the user wanted.

To test a situation without waiting for it, `xtouch-daemon simulate FILE --state call --person Ann` shows what the 8
slots show then, and `--table` shows every combination. A mode goes to `--mode` (`--mode gaming`), the other states
to `--state`. In `simulate`, and in the table of `check-config`, every
channel is present unless it is named absent (`--absent spotify`, or `spotify absent` in a row): the row `default`
is no state on and every channel present. `--playing` and `--person` fill the pools (`auto`, `apps`, `people` and the
pools of the file, e.g. `--playing Cyberpunk2077.exe` for a pool with `@games`); they don't make a channel present
or absent.

## Shortcuts and scripts

The running daemon takes commands from a keyboard shortcut, a bar or a script, also for a channel that is on no
strip:

- `xtouch-daemon channel mic mute toggle` mutes and unmutes the channel `mic`, as its Mute button does.
- `xtouch-daemon channel main choose --toggle Phones,Speaker` switches between two choices of an output.
- `xtouch-daemon channel main volume +5` raises the volume by 5 points; `xtouch-daemon mode gaming` picks a mode.
- `xtouch-daemon sleep on` (`off`, `toggle`) turns the LCDs and lights off, the faders stay; Home Assistant has it as
  `switch.<ns>_sleep`. `[device] sleep_wake` and `sleep_peek` set what a touch wakes meanwhile.

`xtouch-daemon channel` lists the channels; `xtouch-daemon channel NAME` shows one, with its choices. Exit codes
tell a script what went wrong (`xtouch-daemon channel --help`). Give the user the command and where to put it
(e.g. KDE: System Settings, Keyboard, Shortcuts, "Add New", "Command or Script"); don't set up their desktop.

On the control surface, a button does the same with an action: `choose:Phones,Speaker` switches between those
choices, and an LED with `choice:Speaker` is lit while the strip shows that one. Prefer an action over a button
that runs `xtouch-daemon` with `{ run = [...] }`.

## Traps

- Labels are at most 7 characters: that is all the LCD of a strip has room for.
- A pool without a condition (`auto`, `apps`) always has a member for its slot, so a candidate below it never
  shows. `check-config` lists such candidates under `Notes:`.
- A channel without a condition holds its slot also while it is absent: the strip stays dark then, e.g. while
  Spotify doesn't play. Write `"spotify if present"` to let the candidates below it show meanwhile.
- There is no way to hide a channel during a mode or state. While it has no slot (its candidates don't hold), it
  comes onto a slot of `apps` or `auto` as a whole while it plays. Only `exclude` of `[pool.apps]` keeps an
  application off those slots, and always. Tell the user so instead of promising a hide.
- An application belongs to the first `apps` channel in the file whose `match` takes it, e.g. Telegram to a
  `telegram` channel above a channel with `@voip`. `list-apps` shows which channel takes each application.
- A channel shows on one strip at a time. When several slots offer it, the slot that lists it higher gets it (on a
  tie, the left one).
- Name outputs and inputs by the node names of `list-devices`. A Bluetooth address changes with each pair of
  headphones: use a wildcard like `bluez_output.*`.
- The file may hold the `password` of `[mqtt]` or the `token` of `[homeassistant]`. Never repeat them in your answers;
  `password_file` and `token_file` keep them out of the file.
- A program that a button or an LED runs (`run`, `watch`, `poll`) starts with the `PATH` of the daemon's service,
  not with the user's shell. Name programs that aren't in `/usr/bin` by their full path.
- A change of `[mqtt]` needs a restart of the daemon (`systemctl --user restart xtouch-daemon`); a reload doesn't
  take it.
- For flicker ("the strip keeps changing"), record with `xtouch-daemon observe LOG` while it happens, then replay
  it with `xtouch-daemon simulate FILE --replay LOG`: it shows how often each slot changed, and why.

## Learn more

The documentation of this version: https://markusressel.github.io/xtouch-daemon/latest/. These pages (append them
to that address) answer most questions:

- `configuration/slots/`: channels, slots, pools, states, modes, conditions and `[controls]`.
- `configuration/channels/devices/`: outputs and inputs, `choices`, `profiles`.
- `configuration/channels/applications/`: `apps` channels and even loudness.
- `configuration/channels/people/`: the voice chat and the people in it.
- `configuration/channels/custom/`: channels whose parts run programs of the user's.
- `configuration/strip/leds/`: what the buttons do (every action) and what their LEDs show.
- `configuration/strip/encoders/` and `configuration/strip/bindings/`: the encoder, and binding parts to programs
  or Home Assistant.
- `configuration/presets/`, `configuration/behavior/`: the presets, and the general settings.
- `reference/commands/`: every command and its `--json`.
