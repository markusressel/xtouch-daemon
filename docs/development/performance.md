# Performance

The daemon mostly hands work to other programs (the sound server, `pw-record`, the programs of custom channels), but
some of its own work runs often: ten times a second while the meters move, a hundred times a second while a fader
glides, and every time the sound server sends news. `just bench` measures that work, so that a change can show what
it costs or saves:

```text
measure                                     value  unit     baseline  change
import xtouch_daemon.cli                   37.734  ms        297.008  -87 %
xtouch-daemon status --help               271.754  ms        368.665  -26 %
meter tick, with the GUI watching           0.616  ms          1.679  -63 %
meter tick: resolver runs                   0.045  count       8.005  -99 %
step of the slots                           0.516  ms          0.812  -36 %
new state: resolver runs                    9.000  count     265.000  -97 %
...
```

## What it measures

- **The start of the commands**: how long `import xtouch_daemon.cli` and the import of what `run` needs take
  (`python -X importtime`, the fastest of 5 runs), how long `xtouch-daemon --version`, `status --help`, `mode --help`
  and `run --help` take with the start of Python, and which of the big libraries (Qt, pulsectl, D-Bus, MQTT, the
  WebSocket client of Home Assistant, the metrics) a plain `import xtouch_daemon.cli` brings along. A command imports
  its module only when it runs, so `status` and `mode`, which hotkeys and bars run, start without the daemon's
  libraries. `xtouch-daemon --help` and the shell's completion of command names still import every command, for its
  short help: they are as slow as before.
- **A scan of the processes**: the states with `processes` read `/proc` every 2 seconds. This one reads the
  processes of the machine it runs on, nothing else.
- **The daemon with the fakes of the tests**: [tests/perf/bench_daemon.py](https://github.com/markusressel/xtouch-daemon/blob/main/tests/perf/bench_daemon.py)
  runs the daemon on a recording surface and a fake sound server (no control surface, no audio, nothing of the machine), with a
  GUI connected to its live view, and measures:
    - the start: parsing the configuration, the time to `READY=1` and to the first step of the slots;
    - a tick of the meters, a step of the slots, a new state of the sound server, a state that changes nothing, a mode
      switch and a reload: their time, and how often each ran the slot resolver, built a snapshot for the GUI, sent a
      MIDI message, sent a command to the sound server or started a meter capture;
    - building and encoding one snapshot of the live view;
    - the live view with one client connected, in virtual time (so the counts are exact): a volume change that makes
      a fader glide, a mode switch, and 10 s of sound on every strip. For each: the snapshots built, the lines and
      bytes the client got, and the CPU time of the process (the daemon and the client that reads);
    - a snapshot of the sound server with 40 streams: its time and its pulsectl calls.

The counts are exact and the same on every machine. The times depend on the machine and on what else runs on it
(each is the fastest or the median of several runs): compare them only with a run on the same machine, ideally an idle
one. A count that is not a whole number is an average, e.g. a step of the slots that came during the meter ticks.

## The live view

Every change of what the GUI shows builds a snapshot of the whole daemon and sends it, if it tells something new
([Live view](architecture/live-view.md)). The scenarios of the live view, before and after a glide stopped building
a snapshot at every tick of its motor (one run; the CPU times vary by a few ms between runs, the bytes by a few with the digits of the times in the
lines):

| Scenario | Snapshots built | Lines sent | Bytes sent | CPU time |
|---|---|---|---|---|
| A volume that glides a fader, before | 52 | 7 | 56 905 | 79 ms |
| ... after | 3 | 2 | 16 191 | 11 ms |
| A mode switch, before | 52 | 9 | 73 999 | 30 ms |
| ... after | 4 | 4 | 32 406 | 13 ms |
| 10 s of sound on every strip, before and after | 112 | 100 | 814 478 | 105 ms |

While sound plays, every new level of a meter sends the whole snapshot, about 8 KB, 10 times a second.

## Comparing with a baseline

`just bench --save` keeps the run in `.build/bench.json`; every later `just bench` prints the change of each measure
against it. To measure a change, save a baseline before it (e.g. on `main`), then run `just bench` with the change.
`just bench --baseline <file>` compares with another saved run. `BENCH_PROFILE=meter just bench` (or `step`) prints
where the time of the meter ticks (or of the steps) goes, from cProfile.

## What checks it

`just bench` reports, it never fails: a time that depends on the machine would make a flaky check. The tests check
counts instead, which can't vary:

- `status`, `mode` and `why` import none of the big libraries, and no command imports Qt before it runs
  (`tests/cli/test_cli.py`, in a fresh interpreter).
- What each slot shows next, which the live view sends with every change, is worked out once per step of the slots
  (`tests/daemon/test_slots_view.py`).
- The channel of an application is matched once per scene (`tests/slots/test_inputs.py`).
- A state of the sound server that changes nothing sends nothing to the control surface
  (`tests/daemon/test_lifecycle.py`).

A new guard follows the same rule: count calls, messages or imports, never time.

## Waits that stay

Some waits on the paths of a switch are there on purpose and are not slowness to remove:

- A profile switch of a card holds the streams on a hold sink for `HOLD_SETTLE` (0.3 s) before and after it: a
  browser whose stream loses its output right after a move pauses.
- A loudness filter waits `LEAVE_SETTLE` (0.5 s) after its streams left it before it ends, while PipeWire links them
  anew. The shutdown moves the streams out of the filters first, so a stop takes about 2 s.
- The slots gather what comes together for `BATCH` (0.1 s): a game starts several streams and a process.
