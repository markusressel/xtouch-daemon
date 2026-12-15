# Design: actions from outside

Status: phase 1 is built (the `channel` command with `choose`, `Act`, `channels` in the snapshot). Of phase 2, the
actions `volume`, `mute`, `loudness` and `loudness_profile` are built, with the more fields of `ChannelView`. The rest
is proposed.

Other programs should be able to tell the running daemon to do what it already does for a button: a click in polybar,
a shell script, a hotkey, later Home Assistant. This page proposes one interface for it: a group of commands in the
CLI, backed by requests on the socket of the [live view](../architecture/live-view.md), and one registry of actions
that MQTT shares.

The first need: pick a choice of a channel with `choices` (Phones, Speaker, Buds on `main_output`), step to the next
one, and toggle between a subset of them, from a polybar module.

## Why through the daemon

`pactl set-default-sink` or a profile switch from a script works, but the daemon does more than that when it
switches a choice (`strips/device.py`, `ChoiceStrip.choose()`):

- It switches the card profile through the null output, so browsers do not pause their media
  (see the [changelog](https://github.com/markusressel/xtouch-daemon/blob/main/CHANGELOG.md), "no longer pauses the
  media of browsers").
- It remembers the choice to give back after `switch_on_connect` (`_back`), and forgets that on an explicit choice.
- It shows the label of the choice on the strip at once, keeps the fader still while the card switches, and tells
  Home Assistant (`select.<ns>_<id>_output`).

A script that bypasses the daemon gets none of that, and the daemon then "follows" a default it did not set.

## 1. Inventory

What the daemon can already do, and where. "Entry" is how a caller reaches it today.

| Group | Action | Code | Entry today |
|---|---|---|---|
| Choices | make the next choice the default (`default`) | `ChoiceStrip.make_default()` | Select (configurable) |
| | choose a choice by index | `ChoiceStrip.choose()` | Home Assistant select (`_chosen_in_home_assistant`) |
| | show the next choice without switching (`next`) | `ChoiceStrip.show_next()` | a button with `next` |
| | next card profile (`profile`) | `DeviceStrip.do()` | a button with `profile` |
| Volume | set volume, step by the encoder, balance | `VolumeStrip.set_volume()`, `on_fader()`, `strips/knobs.py` | fader, encoder, Home Assistant number |
| | mute, solo (mute others), push to talk | `strips/base.py` `act()`, `talk()`, `env.solo` | Mute, Solo, `talk` |
| | even loudness on/off, next loudness profile | `loudness`, `loudness_profile` in `act()` / `do()` | buttons |
| Media | play/pause, next, previous of a player | `audio/media.py` | encoder `media`, buttons |
| Modes and states | pick a mode, `auto`, next/previous | `Rig.request_mode()` (`rig.py`) | `mode` command, `SetMode`, chord, Home Assistant select |
| | override a state `auto`/`on`/`off` | `Rig.request_override()` | `SetOverride`, Home Assistant select |
| | cycle modes, `mode:<id>`, `toggle:<state>` | `SlotActions` in `act()` | buttons |
| Slots | pin a member to a slot, pick an application | `SlotEngine.pin()`, `pick()` (`daemon/slots.py`) | `[controls]`, hand |
| Programs | `launch`, `run`, `service` (Home Assistant), `easyeffects` | `act()` in `strips/base.py`, `system/launch.py` | buttons, `[controls]` |
| Device | play a strip event (fader, button) | `Play` request, `Surface.play()` | the GUI |
| | start/keep/end the device test | `StartTest` and friends | `xtouch-daemon test`, GUI |
| | forget a remembered device | `ForgetDevice` | GUI |
| Daemon | reload the configuration | `lifecycle.py` (signal, GUI) | `systemctl reload`, GUI |
| | previews of a configuration | `StartPreview`, `KeepPreview`, `EndPreview` | GUI |

Two facts shape the design:

- The button actions are the largest group, and they are already a closed set: `ACTIONS` in `config/buttons.py` plus
  `mode:<id>`, `toggle:<state>` and the programs. They act on a controller (`StripController.act()`), not on a button.
- Only modes and overrides have requests on the socket. Everything on the controllers has no remote entry, except
  the choices of Home Assistant, which skip the shared path (`choose(index)` against `make_default()`).

Not actions, and not in scope: previews, the test, `Play` and `ForgetDevice`. They are the GUI's protocol and stay
typed requests.

## 2. Addressing

A caller names the target by what the configuration calls it.

| Target | Written | Resolves to |
|---|---|---|
| A channel | `main_output` (the id in `[channel.<id>]`) | the controller `SlotMixer.channels["main_output"]` |
| A slot | `slot:3` (1 is leftmost) | the controller that is bound there now, if any |
| A mode | `mode` (a singleton) with a mode name | `Rig.request_mode()` |
| A state | `state:gaming` | `Rig.request_override()` |
| A choice | by label (`Speaker`), else by device pattern, else `#2` (1-based index) | an index into `choices` |

**A channel that is on no strip.** `SlotMixer` builds a controller per channel for as long as the configuration lives
(`binder.py`, `_controller()`: `self.channels[name]`), not per slot. A channel whose slot shows something else keeps
its controller, and with it its choices, its `_back` memory and its `ha_select`. Home Assistant's select works for the
same reason. So a choice of `main_output` can be made while slot 1 shows something else. The strip is not touched. It
shows the new label when the channel returns.

Three kinds of controllers are different:

- Members of a pool (`auto` applications, people, devices of the `devices` pool) are built when they show and closed
  when they go (`_close_gone()`). They have no stable name. Address them through their slot (`slot:3`) or not at all in
  phase 1.
- The `empty` strips have nothing to do.
- A `homeassistant` channel has no choices and no volume: its parts are bound to entities. Actions on it fail with
  "has no choices".

**Labels.** Labels may repeat (`choices.md`: "Labels may repeat"). The match is exact on the title (`label`, else
`device`), then case-insensitive. A title with two matches is an error that lists the indexes; `#N` is always
unique. `ChoiceStrip.options` already makes titles unique for Home Assistant ("Out 2"): the CLI should accept those
names too, so both interfaces use the same words.

**A choice that is not available** (its device or profile is not there, e.g. Buds off) is an error for an explicit
choice: "Buds is not there". For next/previous, unavailable choices are skipped. This is the behavior of Select.

## 3. CLI shape

Constraints: the existing commands are flat verbs on the running daemon (`status`, `why`, `mode`), they share
`--json`, and they open the socket the same way (`cli/modes.py`, `_connect()`). The new interface should look like
them and leave room for more targets than channels.

### Options

| | Shape | For | Against |
|---|---|---|---|
| A | `xtouch-daemon do <target> <action> [args]`, e.g. `do main_output choose Speaker` | one verb, one parser, the registry is the grammar | `do` says nothing; help lists every action on every target; typos in the target and the action fail only at run time |
| B | noun-verb groups: `channel <id> choose ...`, `mode ...`, `state ...`, `slot ...`, `media ...` | reads like the model of the docs (channel, mode, state, slot); `--help` per group is short and exact; `mode` stays as it is | more commands in `main`; a new target kind needs a group |
| C | `xtouch-daemon ctl <target> <action>` (like `systemctl`, `bluetoothctl`) | one namespace for remote control | same weakness as A, and `ctl` is jargon for what the docs call a channel |

### Recommendation: B

It matches the names of the docs ("channel", "pool", "slot", "state", "mode") and the commands that exist. A channel
is the thing the user wrote in the configuration, so `channel main_output ...` is what they would guess.

```shell
# what is there
xtouch-daemon channel                       # list channels with their choice, volume, mute, whether shown
xtouch-daemon channel main_output           # one channel, its choices marked: * active, - not there

# choices
xtouch-daemon channel main_output choose Speaker
xtouch-daemon channel main_output choose --next
xtouch-daemon channel main_output choose --previous
xtouch-daemon channel main_output choose --next --only Phones,Buds   # polybar, left click
xtouch-daemon channel main_output choose Speaker                     # polybar, right click

# volume, mute, loudness, media
xtouch-daemon channel browser volume +5      # percent points; 40 sets; -5 lowers
xtouch-daemon channel browser mute --toggle
xtouch-daemon channel browser loudness --toggle
xtouch-daemon channel browser media play-pause

# the same family for the slots (existing `mode` keeps working)
xtouch-daemon mode gaming
xtouch-daemon state night on
xtouch-daemon slot 3 pick Telegram

# state for a bar
xtouch-daemon watch channel main_output --format '{choice}'
```

`mode` stays a top-level command, because it exists and is short. `state NAME auto|on|off` is new and mirrors
`SetOverride`. `status`, `why` and `list-*` are unchanged: they are queries about the daemon, the new groups are
requests for it to act.

### `choose`

| Form | Meaning |
|---|---|
| `choose LABEL` | choose that choice |
| `choose --next` / `--previous` | the next or previous available choice, wrapping around |
| `choose --next --only A,B` | the next of the subset after the active one; if the active one is not in the subset, the one of the subset that was the default last (else its first) |
| `choose --toggle A,B` | alias of `--next --only A,B`, reads better for two |

"The next of the subset after the active one" uses the order of `choices` in the file, like Select, not the order on
the command line. From a choice outside the subset, it goes back to the member of the subset that was the default
last: with `--toggle Phones,Buds`, Speaker goes back to Buds if Buds played before Speaker. The strip keeps that order
in `ChoiceStrip.recent` (by the names of the choices), over a reload (`SlotMixer.carry()`), not over a restart; with no
member in it, the first of the subset. Unavailable members of the subset are skipped. If none is available, it fails
with exit code 3.

`--only` also works with `--previous`.

### Output, exit codes, errors

Human output is one line, like `mode`: `main_output: Speaker` (the choice that is now being switched to), or
`main_output: Speaker already`. `--json` prints the result data: `{"channel": "main_output", "choice": "Speaker"}`.

| Exit | Meaning |
|---|---|
| 0 | done (the switch started; see below for "done") |
| 1 | the daemon refused: unknown target, action or choice, wrong arguments, "is not there", "needs the slots" |
| 2 | usage error (click's own) |
| 3 | nothing to do that could be done: no available choice in the subset |
| 4 | no daemon, or it did not answer within `TIMEOUT` (`cli/modes.py`) |
| 5 | the daemon is older than this program (does not know `act`) |

Today `mode` exits 1 for all of these (`click.ClickException`). Distinct codes matter for scripts: a hotkey wants to
tell "daemon down" (4) from "no Buds" (1 or 3). The existing commands can adopt the same codes in a later phase.

Error messages are the daemon's sentences, the same as the log: `There is no channel main_output (browser, ...)`,
`Buds is not there`, `main_output has no choices`. They list what is valid, like `request_mode()`.

**When is it done?** The reply says that the switch started, not that the sound server finished: a profile switch
takes up to a few seconds, and the strip flags it as "choosing" meanwhile (`_Choosing`). A script that wants to wait
uses `--wait`: the CLI reads the snapshots after the reply until the channel shows the choice with no switch on its
way (`ChannelView.choosing`), at most 15 seconds, else exit 1. The daemon replies at once either way.

## 4. Wire protocol

### Typed requests or one generic request

| | Typed (`ChooseChoice`, `SetVolume`, ...) | Generic `Act(target, action, args)` |
|---|---|---|
| New action | a dataclass, a codec entry, a `case` in `lifecycle.py` | one entry in the registry |
| Validation | by the type | by the registry (a schema per action) |
| Old daemon | rejects the unknown type with "Can't read the request" | rejects the unknown action with an error |
| GUI and MQTT | share nothing unless built by hand | the registry is the shared part |
| Fits today's code | yes: `SetMode`, `SetOverride` | `SetMode` and `SetOverride` become two actions |

Recommendation: **one generic request**, and keep `SetMode` and `SetOverride` as they are (the GUI and older CLIs
use them, `FEATURES` tells them) while `mode` and `state` move to `Act` in a later phase. The GUI's requests (previews,
test, `Play`) stay typed: they are a conversation with state (`Keep*`), not actions.

```python
@dataclass(frozen=True)
class Act:
    target: str  # "channel:main_output"; later "slot:3", "mode", "state:night", "daemon"
    action: str  # "choose"; later "volume", "mute", ...
    args: dict[str, Any] = field(default_factory=dict)  # JSON values, checked by the action
```

`args` is JSON, so Home Assistant payloads and the CLI parse into the same shape: `{"choice": "Speaker"}`,
`{"step": 1, "only": ["Phones", "Buds"]}`, `{"delta": 5}`.

### Replies

`Reply(kind, ok, message)` has no room for data. Add optional fields, so old lines still decode (`codec.py` builds
`Reply` from a dict):

```python
@dataclass(frozen=True)
class Reply:
    kind: ReplyKind  # + "act"
    ok: bool
    message: str = ""  # for people, as today
    code: str | None = None  # for programs, see below
    data: dict[str, Any] | None = None  # the result: {"channel": "main_output", "choice": "Speaker"}
```

The codes of phase 1: `unknown_target`, `unknown_action`, `bad_args`, `unknown_choice`, `not_there`, `none_there`
(exit 3) and `stopping`. Phase 2 adds `idle`: `volume` or `mute` on a channel that is idle (no level to set, e.g. an
`apps` channel without streams, an output that is not there).

The CLI maps `code` to the exit codes above, so no one parses `message`.

### Versioning and old daemons

- `VERSION` stays 2: the new fields have defaults, and a client ignores unknown ones. Raising it would make every
  older GUI skip all lines (`decode_message` returns None for another version).
- `FEATURES` gets `"act"`. The CLI reads the first snapshot (it does already, `_slots()`), and if `act` is not in
  `features`, it exits 5 with "the daemon is older than this program, restart it".
- The registry is introspectable: `Act("daemon", "actions")` returns the actions and their args, so a newer CLI can
  tell an older daemon "has no action volume" instead of a generic error.

### Queries and `--watch`

The live view already pushes a full `Snapshot` after every change, to every client, and `mode` already reads one
(`_slots()`). A query is therefore not a request:

- `Snapshot.channels: tuple[ChannelView, ...]` (empty from an older daemon): per channel its `id`, the names of its
  `choices`, those `available`, the `choice` and whether a switch to it is on its way (`choosing`). Phase 2 can add
  the volume, mute and where it is shown. It is small: a dozen channels.
- `channel` and `channel ID` read the first snapshot and print.
- `watch` keeps the connection and prints a line whenever the selected fields change: for polybar a `tail`-type module
  (`xtouch-daemon watch channel main_output --format '{choice}'`), no polling, no `pactl subscribe` of its own. The
  filter is in the client; the snapshot is already one JSON line per change. If the volume of a fader move makes too
  many lines (every 100 ms from the hand), the client prints only when the selected fields differ.

One thing to check before building: `Snapshot` is sent for strip animations too, so `channels` must not make the
daemon publish more often. It is part of the dedupe of `LiveServer.changed()`, which already compares what it sent.

A `subscribe` request with a server-side filter is not needed: the stream is the same for all clients, and the cost
of a snapshot is paid anyway.

## 5. Semantics

**One code path with the button.** The registry's action for `choose` calls `ChoiceStrip.choose(index)` and
`--next` calls the same code as Select's `make_default()` (generalized by a subset, see below). A second
implementation in the CLI handler is what this page is meant to avoid. The Home Assistant select calls `choose(index)`
too. So labels, `_back`, the null-output switch and `_Choosing` come along.

`make_default()` finds the next index by `after = [i for i in self.available if i > base]`. A subset is a small
change: pass `only: set[int] | None` and filter `available` first. The method that the button calls stays as it is
(`only=None`).

**Concurrency with a hand.** The daemon is one asyncio loop, and controller methods are plain calls from it: a
request from the socket and an event from the device never run at the same time, they queue.

- A request while a switch is pending goes on from its target, as a press does ("A press while a switch is pending
  goes on from its target").
- An explicit `choose` clears a `pinned_choice` (the strip showed another choice after `next`), as `choose()` does.
- The last one wins: a hand and a script that act within a moment give the later one. There is no lock and no
  "busy" error, except that `show_next()` ignores calls while `_choosing` is set. The registry does not offer
  `show-next` in phase 1.
- A fader the hand holds (touched) is not moved by `volume`: the setter goes the same way as the encoder, which the
  strip applies on the next glide. The exact behavior needs a look at `Strip` (open question).

**Not on the device.** With no device plugged in, the controllers still exist (`Rig` builds them for the surface that
is "off" too), so a request works: the sound server changes, nothing shows. With no sound server, a choice of a device
that is not there is rejected like a button press (`"Buds is not there"`).

**The twin and previews.** The GUI's preview runs a twin rig (`daemon/twin.py`) on a virtual device with its own
controllers and a backend that does not touch the sound server. A request on the socket always goes to the rig of the
device, never to a twin: the twin is bound to the client that started it. While a preview of a configuration runs
on the device (`_previewer`), the rig of the device is the preview's: actions apply to it for as long as it lasts and
are gone with it, as an override is. The reply says nothing special. `Rig.slots.fixed` (the situation of the GUI)
already makes mode and override requests fail ("The mode comes from the situation of the GUI."): the same check
guards actions on states and modes, not on channels.

**During reload and stop.** `_refused()` in `lifecycle.py` gives "The daemon stops." for actions that start something.
Actions are refused while it stops. A reload keeps the clients and rebuilds the controllers: a request in the gap gets
"The daemon reloads, try again" (code `busy`).

**Repeat and idempotence.** `choose Speaker` twice is not an error (the second says it is already there and exits 0).
`--next` is not idempotent, by nature. A `--toggle` of a subset is the polybar case and fine to repeat.

## 6. Relation to MQTT and Home Assistant

Today the same thing is built in three places by hand: the buttons (`act()` / `do()`), the Home Assistant entities
(`ha_select`, `SlotEntities`, `Controls`) and the typed requests. They agree only because one author keeps them in
line.

Proposal: a registry of actions, one entry per (target kind, action), each with:

| Field | Use |
|---|---|
| `name`, `target kind` | `choose` on a `channel` with choices |
| `args` | a small schema (pydantic): types, ranges, what `--help` and `Act("daemon","actions")` show |
| `run(controller, args) -> Result` | the code path of the button |
| `available(controller)` | whether the target has it (a channel with choices) |
| `entity` (optional) | how Home Assistant shows it: a `select` with the titles, a `number`, a `switch`, a `button` |

- The CLI and the socket take the registry as their grammar: `channel main_output choose` exists because the entry
  exists.
- MQTT entities are generated from the entries that have an `entity`, so adding an action adds a Home Assistant
  control. Today's `ha_select` and `volume` entities become two such entries and keep their ids (no change for existing
  installations; the unique ids are the entity ids in Home Assistant).
- Buttons stay as they are: `[...] press = "default"` is still the name in `ACTIONS`. The registry's `choose` with
  `step = +1` is what `default` calls, so the button actions are a subset, each a name for an entry with fixed args.
  Whether `ACTIONS` should become views of the registry is for a later phase; it is not needed for phase 1.

The reason to do it in this order (CLI first, MQTT later): the CLI needs only `run`, `args` and `available`. The
entity part is where the compatibility cost is (ids, retained states, discovery), so it should not block phase 1.

## 7. Security

- The socket is `0600` in `$XDG_RUNTIME_DIR` (a `0700` directory), and the server checks `SO_PEERCRED` against the
  user of the daemon (`peer_uid()`, `_serve()`): other users and root get "takes requests only from the user it
  runs as". Whoever connects can already change modes and play events, and `Play` can press any button. Actions add
  nothing that `Play` of a button did not allow, except that they can reach actions the buttons do not have bound.
- `run`, `launch` and `service` need care. They run programs and call services that the configuration names. Over the
  socket, a request must never carry a program: the action `press` of a button with `run = [...]` runs the program of
  the configuration, not one of the caller. So the registry has no `run` action with `args.argv`. The honest form
  is `channel browser press solo`, which runs what the button is configured to do (`Controller.act(button,
  setup.press)`), and which lets a user trigger their own `[controls]` programs from a hotkey. Phase 3, and only with
  the buttons that exist, never a new command line.
- `not_as_root` (`cli/__init__.py`): the new commands are added to the group that refuse root, as `mode` is.
- Input is bounded: `MAX_REQUEST` stays; `args` are validated by the schema of the action before anything runs;
  `volume` is clamped to the range of the strip.
- No network listener, no token. Home Assistant gets its access through MQTT, not through this socket.

## 8. Plan

| Phase | What | Needs |
|---|---|---|
| 1 | `Act` request, the `Reply` fields, `FEATURES += act`; the registry with `choose` (label, `#N`, next, previous, `--only`, `--toggle`); `channels` in `Snapshot`; CLI `channel` (list, show, `choose`), `--json`, the exit codes for these; the Home Assistant select goes through the same entry; tests (fake backend, recorded replies); docs in `docs/reference/commands.md`, a short guide for polybar, CHANGELOG | `make_default(only)` in `ChoiceStrip` |
| 2 | `watch` with `--format`; `--wait`; `volume`, `mute`, `loudness`, `loudness-profile`, `media`; `mode`, `state` move to `Act` and get the exit codes; `slot N pick` | volume through the strip, media from `audio/media.py` |
| 3 | registry entries generate the MQTT entities; `press <button>` for a configured button; `daemon reload`; the GUI lists the actions (a hotkey editor?) | the entity ids stay stable |

Phase 1 is small on purpose: one new request, one action, one group. It gives polybar everything it needs: the label
in `watch` waits for phase 2, and until then polybar can use `channel main_output --json` on an interval.

Built in phase 1: `daemon/actions.py` (`act()`, `channel_views()`), `ChoiceStrip.step()`, `recent` and `chosen()`,
`Act` and the `Reply` fields in `live/messages.py`, and `cli/channels.py` with `--wait` and the exit codes. The Home
Assistant select already calls `ChoiceStrip.choose()`, the same method `act()` calls, so it needed no change.

Built in phase 2 (`daemon/actions.py`), each on `channel:<id>`, through the code of the device:

| Action | Args | Code path | Data |
|---|---|---|---|
| `volume` | `{"volume": 40}` or `{"delta": -5}`, whole percent | `VolumeStrip.move_volume()`: `set_volume()` clamps to `volume_range()`, the fader follows as for the encoder | `channel`, `volume` (as set) |
| `mute` | `{"muted": true}` or `{"toggle": true}` | `VolumeStrip.set_mute()`, which Mute calls too | `channel`, `muted` |
| `loudness` | `{"on": true}` or `{"toggle": true}` | `AppStrip.do("loudness")`, the button's | `channel`, `loudness`, `profile` |
| `loudness_profile` | `{"profile": "movies"}` or `{"step": 1}` | `do("loudness_profile")`; a named one `AppStrip.set_loudness_profile()`, with the button's LCD notice | `channel`, `profile` |

For the mixer, two actions on custom channels (feature `custom`):

| Action | Args | Code path | Data |
|---|---|---|---|
| `value` | `{"value": 0.7}`, in the units of the channel | `CustomStrip.set_value()`: the value of the fader (else of the encoder) as a move of the fader sets it, clamped to `min`..`max`, the fader follows | `channel`, `value` (as set) |
| `press` | `{"button": "mute"}` | `CustomStrip.press()`: the button's `press` through `act()`, as `Presses` runs it (not its `hold`) | `channel`, `button` |

`value` and `press` on a channel that isn't custom, and `press` of a button whose press does nothing, give
`unknown_action`; `value` on a custom channel without a value (none bound, or absent by `present`) gives `idle`.

`volume` and `mute` on a channel without a volume (`homeassistant`, `empty`, `custom`, `voip`) and `loudness*` on one
without even loudness give `unknown_action`; wrong args `bad_args`, a profile that does not exist too. A wanted state
that is already there (`{"muted": true}` while muted, `{"on": false}` while off, the profile it has) is ok and says
"already". The CLI: `channel ID volume N|+N|-N`, `mute [on|off|toggle]`, `loudness [on|off|toggle]`,
`loudness-profile NAME|--next`.

`ChannelView` tells more about each channel since phase 2, all with defaults (`VERSION` stays 2): `kind` (the type in
the configuration, `SlotMixer.kinds`), `label` (the top line), `color` (the `ColorName` of the LCD, also while idle),
`volume` (a volume just set before the sound server confirms it) and `muted` (both None while idle), `devices` (the
node names of the output or input it controls), `streams` (the indexes of the playback streams, not the stream out of
the loudness filter), and `loudness` and `loudness_profile` (None without even loudness). A custom channel tells
`value` with `value_min`, `value_max` and `value_text` (its `format`), the `level` of its `meter` (0..1), and its
`buttons` whose press does something (`ButtonView`: `name`, `tip` from `describe.button_text()`, `led`). The snapshot
goes out after every request (`on_request()`), every change of the sound server (`_reality_changed()`) and every
change of a value or watch of a custom channel (`CustomStrip.on_change`); `LiveServer` drops one that tells nothing
new.

Polybar in phase 1:

```ini
[module/output]
type = custom/script
exec = xtouch-daemon channel main_output --json | jq -r .choice
interval = 2
click-left = xtouch-daemon channel main_output choose --next --only Phones,Buds
click-right = xtouch-daemon channel main_output choose Speaker
```

In phase 2 `exec = xtouch-daemon channel main_output --watch --format '{label}'` with `tail = true` replaces the
interval. It became an option of `channel` instead of a command `watch`: the channel is named once, and `--format`
prints one line without `--watch` too. `cli/channels.py` (`_watch()`) keeps the connection without a timeout (the
daemon sends a snapshot only when something changes), prints the line only when it differs from the last, prints an
empty line while no daemon runs or the channel isn't there, and connects again every `RECONNECT` (2 s). The filter is
in the client, as planned. A snapshot costs about 0.25 ms to decode, measured with music playing: about 10 a second,
so a watcher takes about 0.25 % of a core. The fields of `--format` are those of `ChannelView`, with words where a bar
needs them (`format_fields()`: `level`, `muted`, `boost`). The guide is
[Status bar](../../guides/status-bar.md).

## 9. Decisions and open questions

Decided for phase 1: the group is `channel`, with `ch` as a short name. A subset follows the order of the file. From a
choice outside the subset, `--next --only` goes back to the member that was the default last. A request returns when
the switch starts, `--wait` waits for it.

Open:

1. **`show-next`** (show another choice on the strip without making it the default): remote use makes little sense;
   leave it out?
2. **Exit codes of the existing commands.** Move `mode`, `status`, `why` to the new codes (1, 3, 4, 5)? It changes
   what scripts see.
3. **Pool members** (an application of `auto`, a person) as targets: only through the slot, or by name
   (`app:Telegram`, `person:Alice`)? Phase 1 has neither.
4. **Volume while a fader is touched**: refuse, apply and let the glide follow, or apply after release?
5. **A request while a GUI preview is on the device**: apply to the previewed rig (proposed) or refuse with "a preview
   runs"?
6. **`press <button>`** (run what a button of a channel is configured to do): do you want it, given the `run`
    consequences in the section on security?
7. **Should Home Assistant get the full registry** (every action as an entity), or only the ones with `entity`
    marked, so the entity list does not grow by itself?
