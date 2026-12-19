"""
The daemon: the surface, the sound server connection and the slots of the current configuration, for as long as it
runs. SIGHUP (`systemctl --user reload xtouch-daemon`) loads the configuration again, SIGTERM/SIGINT stop it, and
it leaves the surface dark, so it is clear that nothing drives it anymore.

While the GUI asks for it (see `live.StartPreview`), the daemon runs the configuration of the GUI instead of the file,
in memory only, and goes back to the file when the GUI ends the preview, goes away or stops sending, or when the file
is loaded again.
"""

import asyncio
import collections
import contextlib
import logging
import os
import signal
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import assert_never

from haad_mqtt_autodiscovery.entity import MQTTEntity
from haad_mqtt_autodiscovery.entity.switch import MQTTSwitch

from xtouch_daemon import __version__
from xtouch_daemon.audio import boost, filters, reconcile
from xtouch_daemon.audio.backend import AudioBackend
from xtouch_daemon.audio.boost import Boosts
from xtouch_daemon.audio.default_volume import DefaultVolume
from xtouch_daemon.audio.latency import Latencies
from xtouch_daemon.audio.loudness import LOUDNESS_FILE_NAME, LoudnessFilters, Wanted, leveling
from xtouch_daemon.audio.media import MediaPlayers
from xtouch_daemon.audio.meter import PW_RECORD
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.audio.reconcile import Reconciler
from xtouch_daemon.config.audio_strips import AppsStripConfig
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.files import default_config_path, parse_config, read_config
from xtouch_daemon.config.model import Config
from xtouch_daemon.daemon import touch_sensors
from xtouch_daemon.daemon.actions import channel_views
from xtouch_daemon.daemon.binder import SlotMixer
from xtouch_daemon.daemon.device_memory import DEVICES_FILE_NAME, DeviceMemory
from xtouch_daemon.daemon.heartbeat import Heartbeat
from xtouch_daemon.daemon.homeassistant import SlotEntities
from xtouch_daemon.daemon.last_good import LAST_GOOD_FILE_NAME, keep
from xtouch_daemon.daemon.metrics import readings
from xtouch_daemon.daemon.rig import Rig
from xtouch_daemon.daemon.slots import PROCESS_INTERVAL, focused_apps
from xtouch_daemon.daemon.touch_sensors import TOUCH_SENSORS_FILE_NAME
from xtouch_daemon.daemon.twin import Twin
from xtouch_daemon.hardware.protocol import StripEvent
from xtouch_daemon.hardware.selftest import TestBench, sweep
from xtouch_daemon.hardware.strip import Strip
from xtouch_daemon.hardware.surface import Surface
from xtouch_daemon.hardware.transport import AlsaPort, Port, SocketPort
from xtouch_daemon.homeassistant.client import HomeAssistant
from xtouch_daemon.live.log import LogBuffer
from xtouch_daemon.live.messages import (
    FEATURES,
    Act,
    DaemonRequest,
    EndPreview,
    EndTest,
    FailingPart,
    ForgetDevice,
    HomeAssistantState,
    KeepPreview,
    KeepTest,
    MqttState,
    Play,
    Reload,
    Reply,
    SetMode,
    SetOverride,
    SetSleep,
    Snapshot,
    StartPreview,
    StartTest,
    TwinView,
    fingerprint,
    text_hash,
)
from xtouch_daemon.live.server import LiveServer, strip_states, voip_state
from xtouch_daemon.metrics import MetricsServer
from xtouch_daemon.mqtt import MqttBridge
from xtouch_daemon.slots.model import DEFAULT
from xtouch_daemon.slots.outcomes import Situation
from xtouch_daemon.slots.recording import Observer
from xtouch_daemon.slots.resolver import Result
from xtouch_daemon.slots.sounding import sounding
from xtouch_daemon.slots.world import Names
from xtouch_daemon.strips.apps import AppStrip
from xtouch_daemon.system import instance, systemd
from xtouch_daemon.system.code import running_code
from xtouch_daemon.system.commands import Commands, SimulatedCommands
from xtouch_daemon.system.easyeffects import EasyEffects
from xtouch_daemon.system.focus import FocusWatch
from xtouch_daemon.system.processes import names_of, running_processes
from xtouch_daemon.system.tasks import (
    BOUNDARY,
    Fatal,
    Steps,
    Supervisor,
    Tasks,
    contained,
    guarded,
    loop_exception_handler,
    report,
    spawn,
)
from xtouch_daemon.system.windows import VisibleWindows
from xtouch_daemon.voip import VoipProvider, build_provider

_LOGGER = logging.getLogger(__name__)

SHUTDOWN_TIMEOUT = 4.0
"""How long the faders may take to move down when the daemon stops (they go slowly, see FADER_SLOW_SMOOTH_TIME)."""
PREVIEW_TIMEOUT = 10.0
"""How long a preview runs without a request of its GUI (`live.KeepPreview`) before the daemon goes back to the file."""
PREVIEW_CHECK = 1.0
"""How often a running preview checks for its GUI and whether the configuration file changed."""
TEST_TIMEOUT = 10.0
"""How long the test of the device runs without a request of its client (`live.KeepTest`)."""
DEVICE_CHECK = 2.0
"""How often the daemon looks for the device of `[device] name` while it drives the virtual one (`device_plugged`)."""
ESSENTIAL = Fatal(failures=5, within=60.0)
"""
The components without which the daemon is pointless (the surface, the slots loop) end it after so many failures:
their state in memory may be broken, and systemd starts the daemon again (see `system.tasks`).
"""
SURFACE = "surface"
"""The component of the connection to the device (see `system.tasks`)."""
LIVE_VIEW = "live view"
"""The component of the live view: it stops last, after the shutdown sequence, which the GUI shows too."""
STOP_TIMEOUT = 5.0
"""Seconds the components of the daemon may take to end once they were cancelled at its stop."""
STOP_DEADLINE = 16.0
"""
Seconds the steps of the stop before the shutdown sequence may take in all: a step that hangs is logged by its name,
and the stop goes on. With `SURFACE_DEADLINE` and `EXIT_GRACE` below the 30 s after which systemd kills the daemon
(`TimeoutStopSec`).
"""
SURFACE_DEADLINE = 10.0
"""
Seconds the shutdown sequence and closing the control surface (then the live view and the metrics) may take, apart
from `STOP_DEADLINE`: however long the steps before took, the strips go dark and the faders down.
"""
EXIT_GRACE = 2.0
"""Seconds the tasks still left after the stop may take to end on their cancellation, then the process exits."""
STEP_TIMEOUT = 5.0
"""Seconds one step of the stop may take, e.g. closing the connection to Home Assistant."""
AUDIO_STEP_TIMEOUT = 8.0
"""
Seconds the loudness filters, and then the boosts, may take to end at the stop. They move their streams back to the
output first, so that no browser pauses: they come first, and get the longest.
"""
FILE_CHECK = 1.0
"""
How often the daemon looks at the configuration file (its time and size). A change is loaded once the file looked the
same twice: an editor writes it in steps.
"""


def mqtt_state(bridge: MqttBridge) -> MqttState:
    """The connection of the bridge, for the live view."""
    return MqttState(
        broker=f"{bridge.config.host}:{bridge.config.port}",
        username=bridge.config.username,
        connected=bridge.connected,
        ready=bridge.ready,
        error=bridge.error,
        entities=bridge.entity_count,
    )


def homeassistant_state(hass: HomeAssistant) -> HomeAssistantState | None:
    """The connection to Home Assistant, for the live view; None while there is none."""
    if hass.config is None:
        return None
    return HomeAssistantState(
        url=hass.config.url,
        connected=hass.connected,
        synced=hass.synced,
        error=hass.error,
        entities=len(hass.states),
        watched=hass.watched,
        version=hass.version,
    )


def _leveling(config: Config) -> dict[str, float] | None:
    """The controls of the leveler of each participant in the voice chat; None without `[voip] leveling`."""
    return leveling(config.loudness.speech) if config.voip is not None and config.voip.leveling else None


def _voip_source(config: Config) -> dict[str, object] | None:
    """What `[voip]` says about where the participants come from: all of it but the leveling."""
    return None if config.voip is None else config.voip.model_dump(exclude={"leveling"})


def device_port(name: str, virtual: bool) -> Port:
    """How to reach the device named `name`, or the virtual device (`[device] virtual`)."""
    return SocketPort(instance.virtual_device_socket_file()) if virtual else AlsaPort(name)


def device_surface(name: str, virtual: bool) -> Surface:
    """The surface of the device named `name`, or of the virtual device (`[device] virtual`)."""
    return Surface(port=device_port(name, virtual))


@dataclass
class TwinSession:
    """The virtual twin of a client of the live view."""

    twin: Twin
    task: asyncio.Task[None]
    seen: float
    """When the client sent its last request for it (the time of the event loop)."""
    last: TwinView | None = None
    """What the client was sent last: the same view again is not sent."""
    due: bool = False
    """Whether a view goes out once the event loop is through with what it does now."""


class Daemon(Rig):
    """
    The rig of the device (see `daemon.rig`), with the configuration file, Home Assistant, the live view of the GUI,
    its previews and its virtual twins.
    """

    def __init__(  # noqa: PLR0913,PLR0915  # takes its collaborators and sets up all its parts
        self,
        config: Config,
        backend: AudioBackend,
        surface: Surface | None = None,
        config_path: Path | None = None,
        capture_command: str = PW_RECORD,
        bridge: MqttBridge | None = None,
        live_socket: Path | None = None,
        players: MediaPlayers | None = None,
        voip_socket: Path | None = None,
        processes: Callable[[], frozenset[str]] = running_processes,
        state_dir: Path | None = None,
        log: LogBuffer | None = None,
        commands: Commands | None = None,
        hass: HomeAssistant | None = None,
        easyeffects: EasyEffects | None = None,
        loudness: LoudnessFilters | None = None,
        boosts: Boosts | None = None,
        last_good: str | None = None,
        latencies: Latencies | None = None,
        default_volume: DefaultVolume | None = None,
    ):
        """
        `bridge` is by default the one of the [mqtt] section, if there is one. `capture_command` is what the meters
        capture with. `live_socket` is where the live view
        for the GUI is served (see `live.server`), None for none. `players` are the media players of the session, for
        `encoder = "media"`. `voip_socket` is where the `bridge` VoIP provider waits for its plugin (by default
        `instance.voip_socket_file()`), `processes` tells the processes that run, for the states. `state_dir` is where
        the slots keep the overrides, the mode picked by hand and the order of the people for the next start (see
        `instance.state_dir()`), None for nowhere. `log` keeps the records of the log for the GUI (`live.WatchLog`).
        `commands` runs the programs of bindings and custom channels (`set`, `watch`, `run`). `hass` is the connection
        to Home Assistant for the parts bound to its entities (it connects while the configuration has some, with
        `[homeassistant]`); the twins read it too. `easyeffects` is the connection to EasyEffects for the buttons and
        LEDs of `{ easyeffects = ... }`, `loudness` runs the loudness filters of the channels with `loudness`,
        `boosts` the boosts of the outputs and inputs of `[boost]`. `last_good`: the errors of the file when `config`
        is the last good configuration instead (see `daemon.last_good`). `latencies` follows how long the audio takes
        to the ear, for the meters (None: they don't wait).
        """
        self.players = players
        self.latencies = latencies
        self.config = config
        """The configuration that runs: the file's, or during a preview the GUI's."""
        self.file_config = config
        """The configuration of the file (the last one that could be used), to go back to after a preview."""
        self.config_path = config_path
        self._previewer: object | None = None
        """The client of the live view whose configuration runs (see `preview()`), None while the file's does."""
        self._preview_seen = 0.0
        """When the previewer sent its last request (the time of the event loop)."""
        self._watchdog: asyncio.Task[None] | None = None
        self._tester: object | None = None
        """The client of the live view whose test of the device runs (see `start_test()`), None while none does."""
        self._test_seen = 0.0
        """When the tester sent its last request (the time of the event loop)."""
        self._test: asyncio.Task[None] | None = None
        """Runs the test: the sweep, then the bench until the tester is gone."""
        self._bench: TestBench | None = None
        """The strips answering their controls, after the sweep."""
        self._twins: dict[object, TwinSession] = {}
        """The virtual twins (see `daemon.twin`), by the client of the live view that asked for them."""
        self.last_good = last_good
        """
        The errors of the file while the daemon runs the last good configuration instead (a start with a file that has
        errors), None while it runs the file. The next file that loads ends it.
        """
        self._last_good_file = state_dir / LAST_GOOD_FILE_NAME if state_dir is not None else None
        self._file_stamp = self._stamp()
        self.file_taken = None if last_good is not None else self._file_text()
        """The `text_hash()` of the text of the file `file_config` comes from; None for none (e.g. no file)."""
        self.file_rejected: tuple[str | None, str] | None = (
            (self._file_text(), last_good) if last_good is not None else None
        )
        """
        The `text_hash()` of the file the daemon loaded last but did not take, and why; None while it runs the file it
        loaded last.
        """
        self.supervisor = Supervisor(self._health_changed)
        """The components that run as long as the daemon, started again when they fail (see `system.tasks`)."""
        self._tasks = Tasks()
        """What the daemon does in the background and that ends (e.g. the availability on MQTT)."""
        self._closing = Tasks()
        """The twins that ended and are stopping (see `_close_twin()`): the shutdown waits for them, uncancelled."""
        self.default_volume = default_volume if default_volume is not None else DefaultVolume(self._tasks)
        """WirePlumber's volume of applications that play for the first time (`behavior.new_app_volume`)."""
        self.heartbeat = Heartbeat(systemd.watchdog_seconds())
        """Tells systemd that the event loop runs, and measures its lag (see `daemon.heartbeat`)."""
        self.code: str | None = None
        """The code the daemon runs (see `system.code`), once known: it is read in a thread as the daemon starts."""
        self.device_plugged = False
        """Whether the device of `[device] name` is plugged in while the daemon drives the virtual one."""
        self.bridge = bridge or (MqttBridge(config.mqtt) if config.mqtt is not None else None)
        if self.bridge is not None:
            self.bridge.on_connection = guarded(self._on_mqtt_connection, "following the MQTT connection")
            self.bridge.on_change = self._changed
        self.sleep_switch: MQTTSwitch | None = None
        """`switch.<ns>_sleep`: the sleep of the control surface in Home Assistant (with `[mqtt]`)."""
        self._sleep_published: bool | None = None
        """What the daemon told Home Assistant of the sleep last, None for nothing yet."""
        if self.bridge is not None:
            self.sleep_switch = MQTTSwitch(
                self.bridge.config.namespace, "sleep", "Sleep", icon="mdi:sleep", device=self.bridge.device
            )
            self.bridge.watch(self.sleep_switch, guarded(self._sleep_from_home_assistant, "following the sleep switch"))
        self._voip_socket = voip_socket or instance.voip_socket_file()
        self._voip_task: asyncio.Task[None] | None = None
        self._device_switch: asyncio.Task[None] | None = None
        """Lets go of the device for another one (a reload with another `[device] name` or `virtual`)."""
        self._scan_processes = processes
        self._slot_processes: tuple[float, frozenset[str]] | None = None
        """When the processes were scanned for the states of the slots last, and what ran."""
        self.slot_entities: SlotEntities | None = None
        """The states, the mode, the channels and the slots in Home Assistant (with slots and [mqtt])."""
        self.hass = hass if hass is not None else HomeAssistant()
        """The connection to the API of Home Assistant, shared by the strips, the controls and the twins."""
        self.hass.on_change = guarded(self._hass_changed, "following Home Assistant")
        self._hass_connected = False
        """Whether the status line said Home Assistant was connected."""
        self.easyeffects = easyeffects if easyeffects is not None else EasyEffects()
        """The connection to EasyEffects, shared by the strips, the controls and the twins."""
        # a scope unit of systemd per filter, or a process of its own: either outlives a crash (see `audio.filters`)
        launcher = filters.launcher() if loudness is None or boosts is None else None
        self.loudness = (
            loudness
            if loudness is not None
            else LoudnessFilters(
                instance.runtime_file().parent,
                backend,
                memory=state_dir / LOUDNESS_FILE_NAME if state_dir is not None else None,
                supervisor=self.supervisor,
                launcher=launcher,
            )
        )
        """The loudness filters of the channels with `loudness` (only the device's strips play through them)."""
        self.boosts = (
            boosts
            if boosts is not None
            else Boosts(instance.runtime_file().parent, backend, supervisor=self.supervisor, launcher=launcher)
        )
        """The boosts of the outputs and inputs of `[boost]`."""
        self.reconciler = Reconciler(backend, self._owned, lambda pid: self.loudness.owns(pid) or self.boosts.owns(pid))
        """Repairs what is left behind or drifted in the sound server (see `audio.reconcile`)."""
        self.boosts.on_settled = self.reconciler.poke
        self._boosted: dict[boost.Key, boost.Wanted] = {}
        """The boosts the daemon wants: those of the devices that were there since the configuration came."""
        self._boost_warned: set[boost.Key] = set()
        """The devices whose boost the log warned about (several keys, or neither mono nor stereo)."""
        commands = commands if commands is not None else Commands()
        commands.hass = self.hass
        commands.easyeffects = self.easyeffects
        commands.loudness = self.loudness
        self.capture_command = capture_command
        """What records the audio of the meters, also of the twins of the GUI that show the world as it is now."""
        self.devices_seen = DeviceMemory(state_dir / DEVICES_FILE_NAME if state_dir is not None else None)
        """The devices the sound server had, for the suggestions of the GUI (see `daemon.device_memory`)."""
        super().__init__(
            config,
            surface or device_surface(config.device.name, config.device.virtual),
            backend,
            self._build_voip(config),
            state_dir=state_dir,
            capture_command=capture_command,
            commands=commands,
            latency=latencies.of if latencies is not None else lambda node: 0.0,
        )
        if state_dir is not None:
            touch_sensors.keep(self.surface.touch_watch, state_dir / TOUCH_SENSORS_FILE_NAME)
        backend.set_hide_streams(config.behavior.hide_streams)
        self.reloads: collections.Counter[bool] = collections.Counter()
        """The reloads of the file, by whether the daemon took it, for the metrics."""
        self.metrics = MetricsServer(lambda: readings(self))
        """Serves the metrics while `[metrics]` is on."""
        self._stop = asyncio.Event()
        self._stopping = False
        """Whether the daemon stops: the live view still shows the shutdown sequence, but takes no more requests."""
        self._mixer_task: asyncio.Task[None] | None = None
        self.surface.on_connection = guarded(self._on_connection, "following the device")
        self.surface.on_change = self._changed
        self.surface.on_meter = self._meters_changed
        self.live = (
            LiveServer(
                live_socket,
                self.snapshot,
                self.on_request,
                self.on_client_closed,
                self.devices_seen.known,
                log,
                strips=lambda: strip_states(self.surface, self.surface.now()),
            )
            if live_socket is not None
            else None
        )

    def _new_mixer(self) -> SlotMixer:
        shared: dict[MQTTEntity, str | None] = {}
        if self.slot_entities is not None:
            self.slot_entities.close()
            self.slot_entities = None
        if self.bridge is not None:
            self.slot_entities = SlotEntities(self.bridge, self.slots, self.config.slots, self.wake_slots)
            shared |= self.slot_entities.entities
        if self.sleep_switch is not None:
            shared[self.sleep_switch] = "OFF"
        return SlotMixer(
            self.surface,
            self.backend,
            self.config,
            self.slots,
            self.desk,
            self.voip,
            bridge=self.bridge,
            players=self.players,
            shared_entities=shared,
            preview=self.previewing,
            processes=self._scan_processes,
            commands=self.commands,
            on_presence=self.wake_slots,
            on_change=self._changed,
        )

    def _configure_surface(self, config: Config) -> None:
        super()._configure_surface(config)
        self.surface.startup, self.surface.shutdown = (
            config.device.pace(startup=True),
            config.device.pace(startup=False),
        )

    # -- control --------------------------------------------------------------------------------------------------

    def stop(self) -> None:
        self._stop.set()

    def reload(self) -> bool:
        """
        Loads the configuration again. A configuration with errors is reported and the current one kept. A preview
        ends: the file runs again (the one before, if the file can't be used).
        """
        taken: bool | None = None
        # never raises: neither SIGHUP's callback nor the watch of the file may end on a bug in it
        with contained("loading the configuration again"):
            taken = self._reload()
        if taken is None:
            # after RELOADING=1: `systemctl reload` waits for it
            systemd.notify("READY=1", "STATUS=Loading the configuration failed, see the log")
            taken = False
        self.reloads[taken] += 1
        return taken

    def request_reload(self) -> Reply:
        """
        A `Reload` of the live view: loads the file unless the daemon runs it already, and tells whether it runs it
        then, or why not.
        """
        now = self._file_text()
        load = now is None or now != self.file_taken or self.last_good is not None
        if load:
            self.reload()
        data = {"file": str(self.config_path or default_config_path()), "hash": self._file_text()}
        if self.file_rejected is not None:
            return Reply("reload", False, self.file_rejected[1], data=data)
        return Reply("reload", True, "loaded" if load else "running", data=data)

    def _reload(self) -> bool:
        systemd.reloading()
        # also for a file with errors: the watch of a preview loads a changed file once
        self._file_stamp = self._stamp()
        try:
            config, text = read_config(self.config_path)
        except ConfigError as e:
            _LOGGER.error(f"Keeping the current configuration: {e}")
            self.file_rejected = (self._file_text(), str(e))
            self._back_to_file("the configuration file has errors, the device runs the one before")
            systemd.notify("READY=1", "STATUS=Configuration has errors, see the log")
            return False
        if config.mqtt != self.config.mqtt:
            # the connection and the entities of the strips depend on it
            _LOGGER.error("Keeping the current configuration: the [mqtt] section changed, restart the daemon instead")
            self.file_rejected = (_hash_of(text), "the [mqtt] section changed: restart the daemon to use it")
            self._back_to_file("the [mqtt] section of the file changed, the device runs the file before")
            systemd.notify("READY=1", "STATUS=The [mqtt] section changed, restart the daemon")
            return False
        previewer = self._previewer
        # the real situation before the configuration runs; the previewer is told below how it went
        self._end_preview("the configuration file changed", tell=False)
        if not self._use(config):
            if self.config is not self.file_config:
                # it went back to the preview's
                self._use(self.file_config)
            _LOGGER.error("Keeping the current configuration: the new one could not be used")
            self.file_rejected = (_hash_of(text), "the configuration could not be used, see the log of the daemon")
            self._tell_ended(previewer, "the configuration file changed but could not be used, the file before runs")
            systemd.notify("READY=1", "STATUS=The configuration could not be used, see the log")
            return False
        self._tell_ended(previewer, "the configuration file was loaded")
        before = self.file_config.device
        if (config.device.name, config.device.virtual) != (before.name, before.virtual):
            # another device: the strips show the same on it once it is connected
            port = device_port(config.device.name, config.device.virtual)
            self._device_switch = spawn(self.surface.use(port), "device switch")
        self.file_config = config
        self.file_taken = _hash_of(text)
        self.file_rejected = None
        self._want_default_volume()
        if self.last_good is not None:
            _LOGGER.info("The configuration file loads again: it replaces the last good configuration")
            self.last_good = None
        if self._last_good_file is not None and text is not None:
            keep(self._last_good_file, self.config_path, text)
        _LOGGER.info("Configuration loaded again")
        systemd.notify("READY=1", self._status())
        return True

    def _use(self, config: Config) -> bool:
        """
        Runs `config` (the file's, or a preview while one runs): its VoIP provider, then like `reconfigure()`, on the
        same broker too; and its connection to Home Assistant. False if that failed (a bug, e.g. in building a strip
        for a valid configuration): the failure is logged, and the configuration that ran before runs again.
        """
        before, voip = self.config, self.voip
        try:
            self._apply(config)
        except Exception as e:  # noqa: BLE001  # a boundary: the configuration before runs again
            report("running the configuration", e, BOUNDARY)
            if before is not config:
                with contained("running the configuration before again"):
                    if self.voip is not voip:
                        # the provider that ran, with its plugins and people (its run was cancelled)
                        self.voip = voip
                        self._start_voip()
                    # what failed may have set it or not: the rest is compared with what ran
                    self.config = before
                    self._apply(before)
            return False
        return True

    def _apply(self, config: Config) -> None:
        # the provider stays for a change of the leveling: its plugins stay connected
        if _voip_source(config) != _voip_source(self.config):
            self._replace_voip(config)
        self.voip.set_leveling(_leveling(config))
        # a new state of the sound server follows, without the streams hidden now
        self.backend.set_hide_streams(config.behavior.hide_streams)
        self.reconfigure(config)
        self._want_loudness()
        self._want_boosts(self.mixer.state, reload=True)
        self._connect_hass()
        self.metrics.configure(config.metrics)
        self._changed()

    def _want_default_volume(self) -> None:
        """
        The volume of new applications of the file's configuration, not of a preview: WirePlumber saves it, and would
        keep the one of a preview after it ended.
        """
        self.default_volume.want(self.file_config.behavior.new_app_volume)

    def _want_loudness(self) -> None:
        """Runs a loudness filter for each channel with `loudness`, and none for the others."""
        self.loudness.want(
            {
                name: Wanted(
                    strip.label or name, strip.loudness == "on", strip.loudness_profile, strip.loudness_profiles
                )
                for name, strip in self.config.slots.channels.items()
                if isinstance(strip, AppsStripConfig) and strip.loudness is not None
            },
            self.config.loudness,
        )

    def _owned(self, state: AudioState) -> reconcile.Wanted:
        """What the daemon runs in the sound server, and the streams its channels move with `state`, for `reconcile`."""
        filtered = frozenset(
            index
            for strip in self.mixer.channels.values()
            if isinstance(strip, AppStrip)
            for index in strip.filter_bound(state)
        )
        return reconcile.Wanted(
            ours=self.loudness.pids() | self.boosts.pids(), boosts=self.boosts.settled(), filtered=filtered
        )

    def _want_boosts(self, state: AudioState, reload: bool = False) -> None:
        """Runs the boosts of `[boost]` (see `audio.boost.wanted()`); a reload warns again."""
        if reload:
            self._boost_warned.clear()
        wanted = boost.wanted(self.config.boost, state, self._boosted, self._boost_warned)
        if wanted != self._boosted or reload:
            self._boosted = wanted
            self.boosts.want(wanted)

    def _connect_hass(self) -> None:
        """
        Connects to Home Assistant with the `[homeassistant]` of the configuration that runs, while it or a twin has
        parts bound to entities; else no connection. Once the daemon runs.
        """
        if self._mixer_task is None:
            return
        section = self.config.homeassistant
        wanted = bool(self.config.slots.entities) or any(
            session.twin.config.slots.entities for session in self._twins.values()
        )
        self.hass.configure(section if wanted else None)

    def _replace_mixer(self) -> None:
        super()._replace_mixer()
        if self._mixer_task is not None:
            # it runs with the daemon: run() starts it otherwise
            self._start_mixer()

    def _replace_voip(self, config: Config) -> None:
        if self._voip_task is not None:
            self._voip_task.cancel()
            self._voip_task = None
        self.voip = self._build_voip(config)
        self._start_voip()

    def _build_voip(self, config: Config) -> VoipProvider:
        assert config.voip is not None, "people share the slots of auto in every configuration"
        provider = build_provider(config.voip, self._voip_socket)
        provider.set_leveling(_leveling(config))
        provider.subscribe(self.wake_slots)
        provider.subscribe(self._reality_changed)
        return provider

    def _start_voip(self) -> None:
        if self._mixer_task is not None:
            self._voip_task = self.supervisor.supervise("voice chat", self.voip.run)

    def _file_text(self) -> str | None:
        """The `text_hash()` of the configuration file now; None without one."""
        try:
            return text_hash((self.config_path or default_config_path()).read_text(encoding="utf-8"))
        except OSError:
            return None

    def _stamp(self) -> tuple[int, int] | None:
        """When the configuration file changed last, and its size; None without a file."""
        try:
            stat = (self.config_path or default_config_path()).stat()
        except OSError:
            return None
        return stat.st_mtime_ns, stat.st_size

    # -- the slots of the device -------------------------------------------------------------------------------------

    def _players(self) -> MediaPlayers | None:
        return self.players

    def _processes(self, now: float) -> frozenset[str]:
        """Scanned every PROCESS_INTERVAL at most (`/proc` is not free)."""
        if self._slot_processes is None or now - self._slot_processes[0] >= PROCESS_INTERVAL:
            self._slot_processes = (now, self._scan_processes())
        return self._slot_processes[1]

    def _stepped(self, result: Result) -> None:
        if self.slot_entities is not None and self.slots.situation is None:
            # Home Assistant never sees a situation the GUI tries
            self.slot_entities.update(result)
        self._reality_changed()

    # -- the live view: the preview of the GUI, modes and overrides ---------------------------------------------------

    @property
    def previewing(self) -> bool:
        """Whether a configuration of the GUI runs instead of the file."""
        return self._previewer is not None

    def on_request(self, client: object, request: DaemonRequest) -> Reply | None:
        """A request of a client of the live view (the user's own, `LiveServer` checks that)."""
        try:
            return self._answer(client, request)
        finally:
            # a preview, a mode, an override: the snapshot tells it
            self._changed()

    def _answer(self, client: object, request: DaemonRequest) -> Reply | None:  # noqa: C901  # a dispatch: one case per request
        if self._stopping:
            return _refused(request)
        match request:
            case StartPreview(config=text, situation=situation, on_device=True):
                return self.preview(client, text, situation)
            case StartPreview(config=text, situation=situation):
                return self.preview_on_twin(client, text, situation)
            case KeepPreview():
                now = asyncio.get_running_loop().time()
                if client is self._previewer:
                    self._preview_seen = now
                if (session := self._twins.get(client)) is not None:
                    session.seen = now
                return None
            case EndPreview():
                self._end_twin(client, None)
                if client is self._previewer:
                    self._back_to_file("the GUI ended it")
                return None
            case SetMode(mode=name):
                return self.request_mode(name)
            case SetOverride(state=name, value=value):
                return self.request_override(name, value)
            case Reload():
                return self.request_reload()
            case SetSleep(on=on):
                return self.request_sleep(on)
            case Act():
                return self.act(request)
            case Play(event=event, preview=True):
                if (session := self._twins.get(client)) is not None:
                    session.twin.play(event)
                return None
            case Play(event=event):
                self.surface.play(event)
                return None
            case StartTest():
                return self.start_test(client)
            case KeepTest():
                if client is self._tester:
                    self._test_seen = asyncio.get_running_loop().time()
                return None
            case EndTest():
                if client is self._tester:
                    self.end_test("the GUI ended it", tell=False)
                return None
            case ForgetDevice(name=name, direction=direction):
                if self.devices_seen.forget(name, direction) and self.live is not None:
                    self.live.publish_known()
                return None
            case _ as unreachable:
                assert_never(unreachable)

    def on_client_closed(self, client: object) -> None:
        """
        A client of the live view went away; if it previewed (the GUI was closed or crashed), the file runs again, if it
        tested the device, the device shows the slots again.
        """
        self._end_twin(client, None)
        if client is self._tester:
            self.end_test("the GUI went away", tell=False)
        if client is self._previewer:
            self._back_to_file("the GUI went away")

    def preview(self, client: object, text: str | None, situation: Situation | None = None) -> Reply:
        """
        Runs the configuration `text` (TOML; None: the file's) of `client` instead of the file, like a reload but
        without the file, which is never written; with a `situation`, the slots show that situation instead of the
        real one (see `SlotEngine.simulate`). One with errors is not used: the reply tells them, and what runs keeps
        running. A second client takes the device over, and the first one is told. The twin of `client` ends: the
        preview is on the device now.
        """
        try:
            config = self.file_config if text is None else parse_config(text, "The previewed configuration")
        except ConfigError as e:
            return Reply("preview", False, str(e))
        if situation is not None and situation.mode not in (DEFAULT, *config.slots.scene.modes):
            return Reply("preview", False, f"No mode {situation.mode} in the configuration.")
        if config.mqtt != self.config.mqtt:
            return Reply(
                "preview",
                False,
                "A preview can't change the [mqtt] section: save it and restart the daemon, or undo the change.",
            )
        self._end_twin(client, None)
        self.end_test("a preview on the device took it")
        previous = self._previewer
        if previous is not None and previous is not client and self.live is not None:
            self.live.tell(previous, Reply("ended", True, "another window previews on the device now"))
        self._previewer = client
        self._preview_seen = asyncio.get_running_loop().time()
        if previous is None:
            _LOGGER.info("Previewing a configuration of the GUI, the file stays as it is")
            self._watchdog = spawn(self._watch_preview(), "preview watch")
        changed = fingerprint(config) != fingerprint(self.config)
        simulated = situation != self.slots.situation
        if simulated:
            _LOGGER.info(f"Showing the situation {situation} of the GUI" if situation else "Showing the real situation")
            self.slots.simulate(situation)
        if previous is None or changed:
            _LOGGER.debug("Running the previewed configuration")
            if not self._use(config):
                self._back_to_file("the previewed configuration could not be used")
                return Reply("preview", False, "The daemon could not run this configuration, see its log.")
        elif simulated and self.mixer.state.connected:
            self.step()
        if previous is None:
            systemd.notify(self._status())
        if (config.device.name, config.device.virtual) != (
            self.file_config.device.name,
            self.file_config.device.virtual,
        ):
            return Reply("preview", True, "The device name and virtual change when the file is saved.")
        return Reply("preview", True)

    # -- virtual twins ----------------------------------------------------------------------------------------------

    def _names(self) -> Names:
        """What is real right now, as plain strings, for the stand-ins of a twin."""
        return Names.of(Observer().observe(self.mixer.state, frozenset(), voip_state(self.voip), time.monotonic()))

    def _situation_now(self) -> Situation:
        """The mode and the states that are on in reality, for a twin of edits without a situation."""
        states = self.slots.simulation.states
        if states is None:
            return Situation()
        on = frozenset(name for name, value in states.values.items() if value and name not in self.slots.scene.modes)
        return Situation(states.mode, on)

    def preview_on_twin(self, client: object, text: str | None, situation: Situation | None) -> Reply:
        """
        Runs the configuration `text` (None: the file's) in `situation` on a twin of `client` (a new one, or the one
        it has: it follows), without a `situation` in the situation of now. One with errors is not used: the reply
        tells them, and the twin it had keeps running. If `client` had the device, the device runs the file again.
        """
        try:
            config = self.file_config if text is None else parse_config(text, "The previewed configuration")
        except ConfigError as e:
            return Reply("preview", False, str(e))
        if situation is not None and situation.mode not in (DEFAULT, *config.slots.scene.modes):
            return Reply("preview", False, f"No mode {situation.mode} in the configuration.")
        if client is self._previewer:
            # it asked for it: no news for it
            self._back_to_file("the preview went to the GUI", tell=False)
        real = situation is None
        situation = self._situation_now() if situation is None else situation
        now = asyncio.get_running_loop().time()
        session = self._twins.get(client)
        if session is None:
            twin = Twin(
                config,
                situation,
                self._names(),
                real=real,
                commands=SimulatedCommands(self.hass, self.easyeffects),
                real_state=lambda: self.mixer.state,
                capture_command=self.capture_command,
            )
            twin.on_change = lambda: self._twin_changed(client)
            task = asyncio.create_task(twin.run(), name="virtual twin")
            task.add_done_callback(lambda done: self._twin_stopped(client, done))
            self._twins[client] = TwinSession(twin, task, now)
            self._connect_hass()
            _LOGGER.debug("A virtual twin for a client of the live view")
            return Reply("preview", True)
        session.seen = now
        if fingerprint(config) != fingerprint(session.twin.config):
            session.twin.reconfigure(config)
            self._connect_hass()
        session.twin.set_situation(situation, real)
        return Reply("preview", True)

    def _end_twin(self, client: object, why: str | None) -> None:
        """Ends the twin of a client, if it has one; with a `why` the client is told."""
        session = self._twins.pop(client, None)
        if session is None:
            return
        self._closing.spawn(self._close_twin(session), "virtual twin closing")
        if not self._stopping:
            self._connect_hass()
        if why is not None and self.live is not None:
            self.live.tell(client, Reply("ended", True, why))
        _LOGGER.debug(f"A virtual twin ended: {why or 'the client asked, or went away'}")

    @staticmethod
    async def _close_twin(session: TwinSession) -> None:
        """Stops a twin and waits until its meters' signals and its task ended."""
        session.task.cancel()
        session.twin.close()
        await asyncio.gather(session.task, return_exceptions=True)
        await session.twin.wait_closed()

    def _twin_stopped(self, client: object, task: asyncio.Task[None]) -> None:
        """A twin's task ended: unless it was ended, it failed, and its client is told (the view would stand still)."""
        session = self._twins.get(client)
        if task.cancelled() or session is None or session.task is not task:
            return
        error = task.exception()
        _LOGGER.error("The virtual twin of a client of the live view stopped", exc_info=error)
        self._end_twin(client, f"the virtual twin failed: {error}" if error else "the virtual twin stopped")

    def _twin_changed(self, client: object) -> None:
        """What the twin of `client` shows may have changed: its view goes out once the event loop is through."""
        session = self._twins.get(client)
        if session is None or session.due:
            return
        session.due = True
        asyncio.get_running_loop().call_soon(self._send_view, client, session)

    def _send_view(self, client: object, session: TwinSession) -> None:
        session.due = False
        if self._twins.get(client) is not session or self.live is None:
            return
        view = session.twin.view()
        if view is None:
            return
        if view == session.last:
            return
        session.last = view
        self.live.tell_view(client, view)

    def _reality_changed(self) -> None:
        """
        What is real changed (the sound server, the voice chat, a step of the slots): the snapshot tells it, and the
        twins follow its names, and its mode and states where they show edits without Simulate.
        """
        self._changed()
        if not self._twins:
            return
        names = self._names()
        situation = self._situation_now()
        for session in self._twins.values():
            session.twin.set_names(names)
            if session.twin.real:
                session.twin.set_situation(situation, real=True)

    async def _watch_twins(self) -> None:
        """Ends the twins that nobody keeps (no request of their client for PREVIEW_TIMEOUT)."""
        while True:
            await asyncio.sleep(PREVIEW_CHECK)
            now = asyncio.get_running_loop().time()
            for client, session in list(self._twins.items()):
                if now - session.seen > PREVIEW_TIMEOUT:
                    self._end_twin(client, f"no word from the GUI for {PREVIEW_TIMEOUT:.0f} s")

    def _end_preview(self, reason: str, tell: bool = True) -> bool:
        """Ends the preview (the previewer is told why) without changing what runs; False when none ran."""
        previewer = self._previewer
        if previewer is None:
            return False
        self._previewer = None
        # the real situation again: what runs next steps the real slots
        self.slots.simulate(None)
        watchdog, self._watchdog = self._watchdog, None
        if watchdog is not None and watchdog is not asyncio.current_task():
            watchdog.cancel()
        if tell and self.live is not None:
            self.live.tell(previewer, Reply("ended", True, reason))
        _LOGGER.info(f"The preview ended, {reason}")
        self._changed()
        return True

    def _tell_ended(self, previewer: object | None, reason: str) -> None:
        """Tells the client whose preview ended why, if there was one."""
        if previewer is not None and self.live is not None:
            self.live.tell(previewer, Reply("ended", True, reason))

    def _back_to_file(self, reason: str, tell: bool = True) -> None:
        """Ends the preview, if one runs, and runs the configuration of the file again."""
        if self._end_preview(reason, tell):
            self._use(self.file_config)
            systemd.notify(self._status())

    async def _watch_preview(self) -> None:
        """Goes back to the file when the GUI stops sending (e.g. it hangs), and loads the file once it changed."""
        while True:
            await asyncio.sleep(PREVIEW_CHECK)
            if self._stamp() != self._file_stamp:
                _LOGGER.info("The configuration file changed during the preview, loading it")
                self.reload()
                return
            if asyncio.get_running_loop().time() - self._preview_seen > PREVIEW_TIMEOUT:
                self._back_to_file(f"no word from the GUI for {PREVIEW_TIMEOUT:.0f} s")
                return

    # -- the test of the device -----------------------------------------------------------------------------------

    @property
    def testing(self) -> bool:
        """Whether the device runs its test (see `start_test()`)."""
        return self._tester is not None

    def start_test(self, client: object) -> Reply:
        """
        Runs the test of the device for `client` (see `hardware.selftest`): the sweep, then every strip answers its
        controls. The slots go on, but nothing of theirs reaches the device until `end_test()`. A preview on the device
        ends; another client that runs the test takes it over, and the first one is told.
        """
        if not self.surface.connected:
            return Reply("test", False, "The device is not connected.")
        now = asyncio.get_running_loop().time()
        previous = self._tester
        self._tester = client
        self._test_seen = now
        if previous is not None:
            if previous is not client and self.live is not None:
                self.live.tell(previous, Reply("test_ended", True, "another window tests the device now"))
            return Reply("test", True)
        self._back_to_file("the device is tested now")
        strips = self.surface.lend()
        self.surface.on_event = self._test_event
        self._test = spawn(self._run_test(strips), "test of the device")
        _LOGGER.info("Testing the device: the slots go on, but don't show on it until the test ends")
        systemd.notify(self._status())
        return Reply("test", True)

    def end_test(self, reason: str, tell: bool = True) -> bool:
        """Ends the test, if one runs (`tell`: its client learns why): the device shows the slots again."""
        tester = self._tester
        if tester is None:
            return False
        self._tester = None
        task, self._test = self._test, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()
        bench, self._bench = self._bench, None
        if bench is not None:
            bench.close()
        self.surface.take_back()
        self.surface.on_event = self.desk.dispatch
        if tell and self.live is not None:
            self.live.tell(tester, Reply("test_ended", True, reason))
        _LOGGER.info(f"The test of the device ended, {reason}")
        systemd.notify(self._status())
        self._changed()
        return True

    async def _run_test(self, strips: list[Strip]) -> None:
        """The sweep, then the bench, until the tester sends nothing for TEST_TIMEOUT."""
        await sweep(self.surface, strips=strips)
        self._bench = TestBench(strips, lambda line: _LOGGER.info(f"Test: {line}"))
        self._bench.start()
        loop = asyncio.get_running_loop()
        # the time of the sweep doesn't count against the GUI
        self._test_seen = max(self._test_seen, loop.time())
        while True:
            await asyncio.sleep(PREVIEW_CHECK)
            if loop.time() - self._test_seen > TEST_TIMEOUT:
                self.end_test(f"no word from the GUI for {TEST_TIMEOUT:.0f} s")
                return

    def _test_event(self, event: StripEvent) -> None:
        """An input on the device while the test has it: the bench answers (nothing during the sweep)."""
        if self._bench is not None:
            self._bench.handle(event)

    async def _watch_device_plugged(self) -> None:
        """
        While the daemon drives the virtual device: whether the device of `[device] name` is plugged in, so the GUI can
        offer to switch to it (see `device_plugged`).
        """
        while True:
            plugged = isinstance(self.surface.port, SocketPort) and AlsaPort(self.config.device.name).present()
            if plugged != self.device_plugged:
                self.device_plugged = plugged
                if plugged:
                    _LOGGER.info(f"{self.config.device.name} is plugged in; the daemon drives the virtual device")
                self._changed()
            await asyncio.sleep(DEVICE_CHECK)

    async def _watch_file(self) -> None:
        """
        Loads the configuration file once it changed and rested (see FILE_CHECK), like a reload (SIGHUP): a file
        with errors is logged and the current configuration stays. A version that was loaded already (e.g. by the
        GUI, which reloads after it saved) is no change, and neither is a file that is gone: the daemon keeps what
        it runs.
        """
        seen = self._file_stamp
        while True:
            await asyncio.sleep(FILE_CHECK)
            stamp = self._stamp()
            if stamp is not None and stamp != self._file_stamp and stamp == seen:
                _LOGGER.info("The configuration file changed, loading it")
                self.reload()
            seen = stamp

    # -- running --------------------------------------------------------------------------------------------------

    def _on_focus(self, pid: int | None) -> None:
        """Another window has the focus: its application comes onto a strip of its pool (`follow_focus`)."""
        if pid is None or not self.config.behavior.follow_focus or self.slots.situation is not None:
            return
        if apps := focused_apps(self.mixer.state, pid):
            self.slots.follow_focus(apps)

    def _on_windows(self, pids: frozenset[int]) -> None:
        """The windows you can see changed: their processes keep channels with `keep_while_visible`."""
        visible = names_of(pids)
        if visible != self.visible:
            self.visible = visible
            self.wake_slots()

    def _learn_code(self, loop: asyncio.AbstractEventLoop) -> None:
        """In a thread: the code the daemon runs, for the snapshot (see `system.code`)."""
        code = running_code()

        def learned() -> None:
            self.code = code
            self._changed()

        with contextlib.suppress(RuntimeError):
            # the loop closed meanwhile
            loop.call_soon_threadsafe(learned)

    async def run(self) -> None:
        """
        Runs until stopped. Raises ComponentFailed when the surface or the slots failed too often (see ESSENTIAL):
        systemd starts the daemon again. Any other component that fails starts again by itself.
        """
        loop = asyncio.get_running_loop()
        handlers = {signal.SIGTERM: self.stop, signal.SIGINT: self.stop, signal.SIGHUP: self.reload}
        for signum, handler in handlers.items():
            loop.add_signal_handler(signum, handler)
        exception_handler = loop.get_exception_handler()
        loop.set_exception_handler(loop_exception_handler)
        supervise = self.supervisor.supervise
        essential = [
            supervise(SURFACE, self.surface.run, fatal=ESSENTIAL),
            supervise("slots", self.follow, fatal=ESSENTIAL),
        ]
        on_state = guarded(self._on_state, "following the sound server")
        supervise("sound server", lambda: self.backend.run(on_state))
        supervise("meters", self.desk.run)
        if self.latencies is not None:
            supervise("latencies", self.latencies.follow)
        if self.bridge is not None:
            supervise("mqtt", self.bridge.run)
        self._want_loudness()
        self._want_default_volume()
        self._start_mixer()
        self._connect_hass()
        self._start_voip()
        self.metrics.configure(self.config.metrics)
        supervise("virtual twins", self._watch_twins)
        supervise("configuration file", self._watch_file)
        supervise("heartbeat", self.heartbeat.run)
        supervise("the device while virtual", self._watch_device_plugged)
        if self.live is not None:
            # the daemon works without it. It stops last, after the shutdown sequence, which the GUI shows too
            supervise(LIVE_VIEW, self.live.run)
        if self.players is not None:
            # a player paused, stopped or closed: the slots look again (see `Observer`)
            self.players.on_change = self.wake_slots
            supervise("media players", self.players.run)
        # about 6 ms in a git checkout, in a thread to start without waiting for it
        threading.Thread(target=self._learn_code, args=(loop,), name="code", daemon=True).start()
        focus = FocusWatch(guarded(self._on_focus, "following the window in focus"))
        if focus.start():
            _LOGGER.info("Following the window in focus (X11)")
        windows = VisibleWindows(guarded(self._on_windows, "following the visible windows"))
        windows.start()
        systemd.notify("READY=1", self._status())
        channels = len(self.config.slots.channels)
        _LOGGER.info(
            f"Running with {channels} channel{'s' if channels != 1 else ''}, waiting for {self.config.device.name}"
        )
        stopped = asyncio.create_task(self._stop.wait())
        keep_filters = False
        try:
            done, _ = await asyncio.wait([stopped, *essential], return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task is not stopped:
                    # an essential component failed too often (ComponentFailed): systemd starts the daemon again, so
                    # the filters play on for the next daemon; in a terminal nothing starts it, they end as at a stop
                    keep_filters = "INVOCATION_ID" in os.environ
                    task.result()
        finally:
            systemd.notify("STOPPING=1")
            focus.close()
            windows.close()
            stopped.cancel()
            # another signal (a second Ctrl+C, or one that `uv run` passes on) must not cut the shutdown short: the
            # faders would stop half way down
            for signum in handlers:
                loop.add_signal_handler(signum, self._stopping_already)
            try:
                await self._shutdown(keep_filters=keep_filters)
            finally:
                for signum in handlers:
                    loop.remove_signal_handler(signum)
                loop.set_exception_handler(exception_handler)

    def _stopping_already(self) -> None:
        _LOGGER.info("Stopping already, the faders are on their way down")

    async def _shutdown(self, keep_filters: bool = False) -> None:
        """
        Leaves the surface dark: first everything stops that could show something on it (the sound server, Home
        Assistant, the mixer, the device's own events), then the shutdown sequence puts the strips away, and only then
        the surface closes. `keep_filters` leaves the loudness filters and boosts running for the next daemon, which
        adopts them (a stop after a failure, which systemd follows with a start): the sound doesn't drop out.
        """
        _LOGGER.info("Stopping")
        self._stopping = True
        self.end_test("the daemon stops")
        self.surface.on_event = lambda event: None
        for client in list(self._twins):
            # not news: the window loses its connection and asks the next daemon
            self._end_twin(client, None)
        self.close()
        # each step within its deadline, all within STOP_DEADLINE
        steps = Steps(STOP_DEADLINE)
        # nothing holds the boosted devices at 100 % any more: they get their volume back
        await steps.step("stopping the repairs", self.reconciler.close(), STEP_TIMEOUT)
        # first, while the sound server is there: the streams go back to the output before their filter ends
        await steps.step("ending the loudness filters", self.loudness.close(keep_filters), AUDIO_STEP_TIMEOUT)
        # after the loudness filters: their streams went to the boosts
        await steps.step("ending the boosts", self.boosts.close(keep_filters), AUDIO_STEP_TIMEOUT)
        if self.bridge is not None:
            # while it is still connected: Home Assistant sees the entities unavailable right away
            await steps.step("closing MQTT", self.bridge.close(), STEP_TIMEOUT)
        await steps.step("closing Home Assistant", self.hass.close(), STEP_TIMEOUT)
        await steps.step("closing EasyEffects", self.easyeffects.close(), STEP_TIMEOUT)
        last = (SURFACE, LIVE_VIEW)
        others = [name for name in self.supervisor.names() if name not in last]
        # the supervisor gives up on a component after STOP_TIMEOUT itself
        await steps.step("stopping the components", self.supervisor.stop(others, STOP_TIMEOUT), STOP_TIMEOUT + 1)
        if self._watchdog is not None:
            self._watchdog.cancel()
            await steps.step("stopping the watchdog", asyncio.wait([self._watchdog]), STEP_TIMEOUT)
        self._tasks.cancel()
        await steps.step("ending the tasks", self._tasks.wait_closed(), STEP_TIMEOUT)
        # their meters' processes end on their own: a cancel would leave them unwaited
        await steps.step("ending the meters", self._closing.wait_closed(), STEP_TIMEOUT)
        await steps.step("ending the strips", self.desk.wait_closed(), STEP_TIMEOUT)
        await steps.step("ending the programs", self.commands.wait_closed(), STEP_TIMEOUT)

        # time of their own: the surface goes dark however long the steps before took
        steps = Steps(SURFACE_DEADLINE)
        await steps.step("the shutdown sequence", self.surface.put_away(), SHUTDOWN_TIMEOUT)

        # its end sends what is still queued and closes the device
        await steps.step("closing the control surface", self.supervisor.stop([SURFACE], STOP_TIMEOUT), STOP_TIMEOUT + 1)
        await steps.step("closing the live view", self.supervisor.stop([LIVE_VIEW], STOP_TIMEOUT), STOP_TIMEOUT + 1)
        await steps.step("closing the metrics", self.metrics.close(), STEP_TIMEOUT)

    def _start_mixer(self) -> None:
        # it replaces the mixer before
        self._mixer_task = self.supervisor.supervise("mixer", self.mixer.run)

    def _on_state(self, state: AudioState) -> None:
        with contained("the loudness filters following the sound server"):
            self.loudness.update(state)
        with contained("the boosts following the sound server"):
            self._want_boosts(state)
            self.boosts.update(state)
        with contained("repairing the sound server"):
            self.reconciler.update(state)
        was_connected = self.mixer.state.connected
        self.on_state(state)
        self._reality_changed()
        if self.devices_seen.see(state) and self.live is not None:
            self.live.publish_known()
        if state.connected != was_connected:
            systemd.notify(self._status())

    # -- sleep ----------------------------------------------------------------------------------------------------

    def request_sleep(self, on: bool | None) -> Reply:
        """Puts the control surface to sleep (`on` True), wakes it (False), or toggles it (None)."""
        sleep = self.surface.sleep
        sleep.set(not sleep.asleep if on is None else on)
        return Reply("sleep", True, "on" if sleep.asleep else "off")

    def _sleep_from_home_assistant(self, entity: MQTTEntity) -> None:
        asleep = (entity.state or "").upper() == "ON"
        # what Home Assistant has now: the daemon need not tell it again
        self._sleep_published = asleep
        if asleep != self.surface.sleep.asleep:
            _LOGGER.info(f"Sleep {'on' if asleep else 'off'} (Home Assistant)")
            self.surface.sleep.set(asleep)

    def _sleep_changed(self) -> None:
        super()._sleep_changed()
        asleep = self.surface.sleep.asleep
        bridge, switch = self.bridge, self.sleep_switch
        if bridge is not None and switch is not None and asleep != self._sleep_published:
            self._sleep_published = asleep
            self._tasks.spawn(bridge.set_state(switch, "ON" if asleep else "OFF"), "mqtt sleep")
        systemd.notify(self._status())
        self._changed()

    def _on_connection(self, connected: bool) -> None:
        if not connected:
            self.end_test("the device went away")
        # the surface shows everything again by itself after a connect
        systemd.notify(self._status())
        if self.bridge is not None:
            # Home Assistant greys out the entities of a device that is not there
            self._tasks.spawn(self.bridge.set_available(connected), "mqtt availability")

    def _on_mqtt_connection(self, connected: bool) -> None:
        self.mixer.refresh()
        if not connected and self.slot_entities is not None:
            self.slot_entities.forget()
        systemd.notify(self._status())

    def _hass_changed(self) -> None:
        """The connection to Home Assistant changed: the status line says it when it came or went."""
        if self.hass.connected != self._hass_connected:
            self._hass_connected = self.hass.connected
            systemd.notify(self._status())
        self._changed()

    def _changed(self) -> None:
        """Something the snapshot tells may have changed: the live view sends it (see `LiveServer.changed()`)."""
        if self.live is not None:
            self.live.changed()

    def _meters_changed(self) -> None:
        """Only a meter changed: the live view builds only the strips anew."""
        if self.live is not None:
            self.live.strips_changed()

    def _health_changed(self) -> None:
        """A component failed, or runs again: the status line and the snapshot tell it."""
        systemd.notify(self._status())
        self._changed()

    def snapshot(self) -> Snapshot:
        """What the daemon and the device do right now, for the live view of the GUI."""
        return Snapshot(
            config=fingerprint(self.config),
            device=self.surface.connected,
            sound_server=self.mixer.state.connected,
            mqtt=None if self.bridge is None else self.bridge.connected,
            strips=strip_states(self.surface, self.surface.now()),
            mqtt_state=None if self.bridge is None else mqtt_state(self.bridge),
            daemon_version=__version__,
            daemon_code=self.code,
            file_taken=self.file_taken,
            config_file=str(self.config_path or default_config_path()),
            file_rejected=None if self.file_rejected is None else self.file_rejected[0],
            file_error=None if self.file_rejected is None else self.file_rejected[1],
            preview=self.previewing,
            features=FEATURES,
            voip=voip_state(self.voip),
            slots=self.slots.view(),
            virtual=isinstance(self.surface.port, SocketPort),
            simulated=self.slots.situation is not None,
            test=self.testing,
            device_plugged=self.device_plugged,
            homeassistant=homeassistant_state(self.hass),
            sounding=sounding(
                self.slots.scene,
                self.mixer.state,
                (participant.name for participant in self.voip.participants if participant.talking),
            ),
            broken_touch=tuple(sorted(index + 1 for index in self.surface.broken_touch)),
            stuck_touch=tuple(sorted(index + 1 for index in self.surface.stuck_touch)),
            channels=channel_views(self.mixer.channels, self.mixer.kinds, self.boosts.decibels),
            hide_streams=self.config.behavior.hide_streams,
            meter_smoothing=self.config.behavior.meter_smoothing_args(),
            last_good=self.last_good is not None,
            asleep=self.surface.sleep.asleep,
            failing=tuple(
                FailingPart(health.name, health.state.value, health.restarts, health.error)
                for health in self.supervisor.unhealthy()
            ),
        )

    def _status(self) -> str:
        device = self.config.device.name
        surface = f"{device} connected" if self.surface.connected else f"waiting for {device}"
        sound = "sound server connected" if self.mixer.state.connected else "waiting for the sound server"
        mqtt = ""
        if self.bridge is not None:
            mqtt = ", MQTT connected" if self.bridge.connected else ", waiting for MQTT"
        if self.hass.config is not None:
            mqtt += ", Home Assistant connected" if self.hass.connected else ", waiting for Home Assistant"
        preview = ", previewing unsaved changes of the GUI" if self.previewing else ""
        test = ", testing the device" if self.testing else ""
        asleep = ", asleep" if self.surface.sleep.asleep else ""
        # e.g. ", meters backing off (3 restarts)"
        failing = "".join(
            f", {health.name} {health.state} ({health.restarts} restart{'s' if health.restarts != 1 else ''})"
            for health in self.supervisor.unhealthy()
        )
        last_good = ", the file has errors: running the last good configuration" if self.last_good is not None else ""
        return f"STATUS={surface}, {sound}{mqtt}{preview}{test}{asleep}{last_good}{failing}"


def _hash_of(text: str | None) -> str | None:
    """The `text_hash()` of a file's text; None for the example configuration (no file)."""
    return text_hash(text) if text is not None else None


def _refused(request: DaemonRequest) -> Reply | None:
    """The answer to a request of the live view while the daemon stops: no to what would start something."""
    why = "The daemon stops."
    match request:
        case StartPreview():
            return Reply("preview", False, why)
        case StartTest():
            return Reply("test", False, why)
        case SetMode():
            return Reply("mode", False, why)
        case SetOverride():
            return Reply("override", False, why)
        case Reload():
            return Reply("reload", False, why)
        case SetSleep():
            return Reply("sleep", False, why)
        case Act():
            return Reply("act", False, why, code="stopping")
        case _:
            return None
