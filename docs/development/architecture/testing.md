# Testing

The tests run without hardware and without a sound server. `just test` runs them, `just coverage` fails below 92 %
line and branch coverage, or below 93 % without the Qt Quick window (`gui/quick`), which the tests drive through its backends and its items.

## What stands in for what

| Part | Tested against |
|---|---|
| The protocol codec, the MIDI parser | Captured messages. |
| The raw MIDI device | A FIFO. |
| The `Surface` | A recording `send`, and end to end the `SimulatedDevice` in memory (`tests/support/simulator.py`, on the fake clock of the test) and over its socket. |
| The strips, the mixer, the daemon | A fake `AudioBackend`. |
| `PulseBackend` | A fake pulsectl connection. |
| The meters | A fake `pw-record` script. |
| The MQTT bridge, `homeassistant` strips | An in-memory broker (`tests/support/mqtt.py`): retained messages, subscriptions, last wills, lost connections. |
| The API of Home Assistant | An in-memory Home Assistant (`tests/support/homeassistant.py`): its WebSocket messages, entities that change, services called, a refused token, a lost connection. |
| The live view | A real Unix socket in a short temporary directory: clients that read, that don't read and that go away; requests of the user, of other users and too long ones; the live preview through the daemon. |
| The GUI's live preview | A fake live view (a `QLocalServer`) that answers like the daemon. |
| The Mumble plugin | Built with CMake and loaded into a fake Mumble (`integrations/mumble/test/fake_mumble.c`) that calls its callbacks as a script says, against a real `BridgeProvider`. Skipped without cmake and a C compiler. |
| The TeamSpeak plugin | The same with a fake TeamSpeak (`integrations/teamspeak/test/fake_teamspeak.c`), which aborts on a call into TeamSpeak from a callback. Skipped without cmake and a C compiler, or without TeamSpeak's plugin SDK, which the first build downloads. |
| The GUI | The domain with files in a temporary directory and a fake `systemctl`; the window in Qt Quick with pytest-qt on the offscreen platform (Qt Quick's software renderer), a fake sound server, and dialogs the tests answer; they find items by their `objectName` (`tests/support/quick.py`). |

The resolver and the state engine are pure, so each rule of [channels, states and slots](../design/slots/index.md)
has unit tests (`tests/slots/`), and one keeps the table of [its example](../design/slots/index.md#an-example) in line
with the file.

## Where things go

- The tests mirror the packages of the source (`tests/config/`, `tests/strips/`, `tests/gui/quick/`, ...).
- Fixtures are in the `conftest.py` files: `tests/conftest.py` has the guards every test gets (no processes left
  behind, nothing of the machine touched, no programs started) and the common fakes; the packages have their own
  (e.g. the window in `tests/gui/quick/conftest.py`).
- What tests import, fakes and helpers, is in `tests/support/`, never in a `conftest.py` or another test module
  (e.g. the fake hosts of the voice chat plugins in `tests/support/plugins.py`).

## Independent of each other

The tests run in parallel, each worker a process of its own, so a test can't rely on another one running before it.
State that lives in a module (a cache, a counter, `sys.modules`) stays for the next test in the same worker: a test
that changes it puts it back (`monkeypatch`), and a test of a counter checks how much it grew, not its value.

`just test-shuffled` runs the tests in a random order (with pytest-randomly) and finds a test that depends on the
order. It prints the seed in its header; `just test-shuffled -n0 --randomly-seed=<seed>` runs that order again in one
process.

## Keeping them fast

Almost all the time of the tests goes into the window (`tests/gui/quick/`): the QML is loaded for most of them.

- A test that only calls the backends of the window and reads what they hold (a form, a page, the controls of a
  slot) takes `app`, the `App` without the window, instead of `ui`: it takes about 10 ms instead of about half a
  second. A test that clicks, types or looks at an item takes `ui`.
- The window builds what does not show yet (the form of a channel type, see [the GUI](gui.md)) the first time it
  shows, so a test pays only for the pages it opens.
- A test about colors sets the mode of `Theme` and reads the result from the item; one test switches the theme for real. A test about a layout resizes the window instead.
- `no_leaks` collects the garbage after every test. The objects of the imports are frozen after the collection
  (`gc.freeze()` in `tests/conftest.py`), so it looks only at what the test made: about 1 ms instead of 25 ms.
- `just test` and CI hand out the tests with `--dist worksteal`: a worker that is done takes tests from the others, so
  a slow test at the end does not keep the rest waiting. CI runs the static checks (ruff, codespell, pyright) in a job
  beside the one of the tests.
