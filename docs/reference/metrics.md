# Metrics

With [`[metrics]`](../configuration/behavior.md#metrics) on, the daemon serves these metrics at `/metrics`, in the
text format of Prometheus. They are read from the daemon at each scrape. A strip is numbered from 1 on the left; a
counter starts at 0 when the daemon starts.

## The daemon and its connections

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `xtouch_daemon_info` | info | `version` | The version of the daemon. |
| `xtouch_surface_connected` | gauge | | 1 while the control surface is connected. |
| `xtouch_surface_virtual` | gauge | | 1 while the daemon drives the virtual control surface. |
| `xtouch_surface_connects_total` | counter | | How often the control surface was connected. More than 1: it was unplugged or switched off. |
| `xtouch_sound_server_connected` | gauge | | 1 while the sound server is connected. |
| `xtouch_mqtt_connected` | gauge | | 1 while the MQTT broker is connected. Only with `[mqtt]`. |
| `xtouch_homeassistant_connected` | gauge | | 1 while the API of Home Assistant is connected. Only while a part is bound to an entity. |
| `xtouch_homeassistant_entities` | gauge | | The entities of Home Assistant the daemon knows. |
| `xtouch_voip_connected` | gauge | `provider` | 1 while the voice chat is connected (`bridge`: a plugin is). |
| `xtouch_voip_participants` | gauge | | The participants of the voice chat. |
| `xtouch_reloads_total` | counter | `result` | The configuration loaded again: `ok`, or `failed` when the daemon kept the one before. |
| `xtouch_program_runs_total` | counter | `kind`, `result` | The programs of bindings: `kind` is `run`, `poll` or `watch` (a start); `result` is `ok`, or `failed` when it could not start, failed or took too long. |
| `xtouch_preview_running` | gauge | | 1 while the daemon runs unsaved changes of the [GUI](../guides/gui.md). |
| `xtouch_test_running` | gauge | | 1 while the self-test of the GUI has the control surface. |
| `xtouch_simulation_running` | gauge | | 1 while Simulate of the GUI decides the slots. |
| `xtouch_last_good_running` | gauge | | 1 while the daemon runs the [last good configuration](../configuration/index.md#a-file-with-errors-at-the-start), because the file had errors when it started. |
| `xtouch_event_loop_lag_seconds` | gauge | | Seconds the last tick of the daemon's event loop came late. The loop ticks every second; a lag above 0.5 s means something blocked it, and the log says so. |
| `xtouch_event_loop_lag_max_seconds` | gauge | | The longest lag of the event loop since the daemon started, in seconds. |
| `xtouch_component_restarts_total` | counter | `component` | How often a part of the daemon failed and started again, e.g. `meters`, `sound server`. |
| `xtouch_component_running` | gauge | `component` | 1 while a part of the daemon runs, 0 while it waits to start again after a failure. |
| `xtouch_task_failures_total` | counter | `kind` | Exceptions the daemon caught and logged: `task` (work in the background), `boundary` (a part that another one called), `loop` (what reached the event loop). |
| `xtouch_timeouts_total` | counter | `program` | Calls to another program that got no answer within their deadline: `sound server` (the daemon then connects to it again), `media players` (the player is skipped), `stop` (a step of the daemon's stop that took too long). See [`run`](commands.md#run). |

## Slots, states and modes

What the [slots](../configuration/slots.md#slots) show: each slot shows a [channel](../configuration/channels/index.md),
which a [pool](../configuration/slots.md#pools-of-channels) may hand out.

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `xtouch_mode` | gauge | `mode` | 1 for the mode that is on (`default` without another one). |
| `xtouch_state_active` | gauge | `state` | 1 while a state is on, 0 while it is off. |
| `xtouch_slot_channel` | gauge | `slot`, `channel`, `pool`, `member` | 1 for the channel each slot shows. `pool` and `member` say which pool handed it out and what: an application (`app:firefox`) or a person (`person:Alice`). A slot that shows nothing has no line. |
| `xtouch_pool_waiting` | gauge | `pool` | The members of a pool that got no slot. |

## The control surface

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `xtouch_strip_fader` | gauge | `strip` | Where the fader should be, from 0 at the bottom to 1 at the top. |
| `xtouch_strip_lit` | gauge | `strip` | 1 while the LCD is lit. |
| `xtouch_faders_broken_touch` | gauge | | The faders whose touch sensor seems broken (see `touchless_faders`). |
| `xtouch_button_presses_total` | counter | `strip`, `button` | The presses of Rec, Solo, Mute and Select (`button` is `rec`, `solo`, `mute` or `select`). |
| `xtouch_encoder_steps_total` | counter | `strip` | The steps the encoder was turned, both ways. |
| `xtouch_encoder_pushes_total` | counter | `strip` | The pushes of the encoder. |
| `xtouch_fader_touches_total` | counter | `strip` | The touches of the fader. |

## The sound server

Only while the sound server is connected.

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `xtouch_audio_outputs` | gauge | | The outputs, e.g. your headphones and speakers. |
| `xtouch_audio_inputs` | gauge | | The inputs, e.g. your microphone. |
| `xtouch_audio_streams` | gauge | `app` | The streams of the applications that play, by application. |
| `xtouch_loudness_filters` | gauge | | The loudness filters of channels that run. |

## The process

The metrics that the Python client of Prometheus has for every program: `process_cpu_seconds_total`,
`process_resident_memory_bytes`, `process_open_fds`, `process_start_time_seconds` and others, `python_info`, and
`python_gc_*` for Python's garbage collector.
