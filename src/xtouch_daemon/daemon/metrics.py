"""
What the daemon tells Prometheus (`[metrics]`, served by `metrics.MetricsServer`): read at each scrape from what the
daemon knows (its `snapshot()`, the sound server) and from what it counted (the hands on the device, the programs,
the reloads). The names and labels are listed in `docs/reference/metrics.md`.
"""

from collections import Counter
from collections.abc import Iterator
from typing import TYPE_CHECKING

from prometheus_client.metrics_core import CounterMetricFamily, GaugeMetricFamily, InfoMetricFamily, Metric

from xtouch_daemon import __version__
from xtouch_daemon.system import tasks

if TYPE_CHECKING:
    from xtouch_daemon.daemon.lifecycle import Daemon

PREFIX = "xtouch_"


def _gauge(name: str, documentation: str, value: float) -> GaugeMetricFamily:
    return GaugeMetricFamily(PREFIX + name, documentation, value=value)


def _gauges(name: str, documentation: str, labels: list[str], values: dict[tuple[str, ...], float]) -> Metric:
    family = GaugeMetricFamily(PREFIX + name, documentation, labels=labels)
    for key, value in sorted(values.items()):
        family.add_metric(list(key), value)
    return family


def _counters(name: str, documentation: str, labels: list[str], values: dict[tuple[str, ...], float]) -> Metric:
    family = CounterMetricFamily(PREFIX + name, documentation, labels=labels)
    for key, value in sorted(values.items()):
        family.add_metric(list(key), value)
    return family


def readings(daemon: Daemon) -> Iterator[Metric]:
    """The metrics of `daemon` now."""
    snapshot = daemon.snapshot()
    yield InfoMetricFamily(PREFIX + "daemon", "The version of the daemon.", value={"version": __version__})

    # connections
    yield _gauge("surface_connected", "1 while the control surface is connected.", snapshot.device)
    yield _gauge("surface_virtual", "1 while the daemon drives the virtual control surface.", snapshot.virtual)
    yield _counters(
        "surface_connects", "How often the control surface was connected.", [], {(): daemon.surface.connects}
    )
    yield _gauge("sound_server_connected", "1 while the sound server is connected.", snapshot.sound_server)
    if snapshot.mqtt is not None:
        yield _gauge("mqtt_connected", "1 while the MQTT broker is connected.", snapshot.mqtt)
    if snapshot.homeassistant is not None:
        hass = snapshot.homeassistant
        yield _gauge("homeassistant_connected", "1 while the API of Home Assistant is connected.", hass.connected)
        yield _gauge("homeassistant_entities", "The entities of Home Assistant the daemon knows.", hass.entities)
    if snapshot.voip is not None:
        voip = snapshot.voip
        yield _gauges(
            "voip_connected",
            "1 while the voice chat is connected, by provider.",
            ["provider"],
            {(voip.provider,): voip.connected},
        )
        yield _gauge("voip_participants", "The participants of the voice chat.", voip.participants)

    # what the daemon does
    yield _gauge("preview_running", "1 while the daemon runs unsaved changes of the GUI.", snapshot.preview)
    yield _gauge("test_running", "1 while the self-test of the GUI has the control surface.", snapshot.test)
    yield _gauge("simulation_running", "1 while Simulate of the GUI decides the slots.", snapshot.simulated)
    yield _gauge(
        "last_good_running",
        "1 while the daemon runs the last good configuration: the file had errors when it started.",
        snapshot.last_good,
    )
    yield _gauge("event_loop_lag_seconds", "Seconds the last tick of the event loop came late.", daemon.heartbeat.lag)
    yield _gauge(
        "event_loop_lag_max_seconds", "The longest lag of the event loop since the start.", daemon.heartbeat.longest
    )
    yield _counters(
        "component_restarts",
        "How often a part of the daemon failed and started again, by part.",
        ["component"],
        {(name,): count for name, count in daemon.supervisor.all_restarts().items()},
    )
    yield _gauges(
        "component_running",
        "1 while a part of the daemon runs, 0 while it waits to start again after a failure, by part.",
        ["component"],
        {(health.name,): health.state is tasks.Health.RUNNING for health in daemon.supervisor.health()},
    )
    yield _counters(
        "task_failures",
        "Exceptions the daemon caught and logged, by where: a task, a boundary between parts, the event loop.",
        ["kind"],
        {(kind,): tasks.failures[kind] for kind in (tasks.TASK, tasks.BOUNDARY, tasks.LOOP)},
    )
    yield _counters(
        "timeouts",
        "Calls to another program that got no answer within their deadline, by program: sound server, media"
        " players, stop (a step of the stop of the daemon).",
        ["program"],
        {(program,): count for program, count in tasks.timeouts.items()},
    )
    yield _counters(
        "reloads",
        "The configuration loaded again, by whether it was taken.",
        ["result"],
        {(_result(ok),): count for ok, count in daemon.reloads.items()},
    )
    yield _counters(
        "program_runs",
        "The programs of bindings, by how they run and whether they did their part.",
        ["kind", "result"],
        {(kind, _result(ok)): count for (kind, ok), count in daemon.commands.ran.items()},
    )

    # slots, states and modes
    if snapshot.slots is not None:
        slots = snapshot.slots
        yield _gauges("mode", "1 for the mode that is on.", ["mode"], {(slots.mode,): 1})
        yield _gauges(
            "state_active",
            "1 while a state is on, by state.",
            ["state"],
            {(state.name,): state.value for state in slots.states if not state.mode},
        )
        yield _gauges(
            "slot_channel",
            "1 for the channel each slot shows, with the pool and the member it hands out.",
            ["slot", "channel", "pool", "member"],
            {
                (str(view.slot), view.channel or "", view.pool or "", view.member or ""): 1
                for view in slots.slots
                if view.channel is not None
            },
        )
        yield _gauges(
            "pool_waiting",
            "The members of each pool that got no slot.",
            ["pool"],
            {(pool,): len(members) for pool, members in slots.waiting.items()},
        )

    # the control surface
    yield _gauges(
        "strip_fader",
        "Where the fader of each strip should be, 0 at the bottom to 1 at the top.",
        ["strip"],
        {(str(index + 1),): strip.fader for index, strip in enumerate(snapshot.strips) if strip.fader is not None},
    )
    yield _gauges(
        "strip_lit",
        "1 while the LCD of a strip is lit.",
        ["strip"],
        {(str(index + 1),): strip.color != "off" for index, strip in enumerate(snapshot.strips)},
    )
    yield _gauge("faders_broken_touch", "The faders whose touch sensor seems broken.", len(snapshot.broken_touch))
    used: Counter[tuple[str, int, str]] = daemon.surface.used
    yield _counters(
        "button_presses",
        "The presses of the buttons, by strip and button.",
        ["strip", "button"],
        {(str(strip), button): count for (what, strip, button), count in used.items() if what == "button"},
    )
    for what, documentation in (
        ("encoder_steps", "The steps the encoders were turned, by strip."),
        ("encoder_pushes", "The pushes of the encoders, by strip."),
        ("fader_touches", "The touches of the faders, by strip."),
    ):
        kind = {"encoder_pushes": "encoder_push", "fader_touches": "fader_touch"}.get(what, what)
        yield _counters(
            what,
            documentation,
            ["strip"],
            {(str(strip),): count for (used_kind, strip, _), count in used.items() if used_kind == kind},
        )

    # the sound server
    audio = daemon.mixer.state
    if audio.connected:
        yield _gauge("audio_outputs", "The outputs of the sound server.", len(audio.outputs))
        yield _gauge("audio_inputs", "The inputs of the sound server.", len(audio.inputs))
        apps: Counter[str] = Counter(stream.app for stream in audio.streams)
        yield _gauges(
            "audio_streams",
            "The streams of the applications that play, by application.",
            ["app"],
            {(app,): count for app, count in apps.items()},
        )
        yield _gauge("loudness_filters", "The loudness filters of channels that run.", len(audio.filters))


def _result(ok: bool) -> str:
    return "ok" if ok else "failed"
