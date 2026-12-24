"""
The mixer window's backend (`mixer` in `MixerWindow.qml`): the strips of the sound server, of the daemon's channels
and of the sound cards (`strips`, from `gui.domain.mixer`), the levels of the meters, and what a click, a drag or a
turn of the wheel changes. Plain changes go to the sound server through the mixer's own connection (`MixerAudio`); a
change of a channel goes to the daemon (`DaemonLink`), as a button of its strip, so the strip, its LCD and Home
Assistant follow.
"""

import math
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]
from PyQt6.QtQml import QQmlEngine

from xtouch_daemon.audio.media import MediaPlayers
from xtouch_daemon.audio.meter import Capturer
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Direction
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.gui.domain import boost_file
from xtouch_daemon.gui.domain.looks import METER_TONES, meter_leds
from xtouch_daemon.gui.domain.mixer import (
    MAX_VOLUME,
    DaemonView,
    Section,
    app_rows,
    carry_expanded,
    channel_volumes,
    custom_text,
    decibel_text,
    mixer_strips,
    stream_homes,
    volume_text,
)
from xtouch_daemon.gui.domain.mixer_holds import StreamHolds, hold_timer
from xtouch_daemon.gui.domain.mixer_levels import DEFAULT_SMOOTHING, level_targets
from xtouch_daemon.gui.domain.mixer_writes import Change, Control, MixerBackend, act_of, write_of
from xtouch_daemon.gui.domain.tokens import Size
from xtouch_daemon.gui.domain.volume import FINE_STEP, PAGE_STEP, STEP, Range
from xtouch_daemon.gui.quick.mixer.audio import LOST, MixerAudio
from xtouch_daemon.gui.quick.mixer.boost import BoostWriter
from xtouch_daemon.gui.quick.mixer.link import DaemonLink
from xtouch_daemon.gui.quick.mixer.settings import MixerSettings
from xtouch_daemon.gui.quick.models import KeyedListModel
from xtouch_daemon.gui.quick.settings import load_zoom, save_zoom, zoom_step, zoom_text
from xtouch_daemon.gui.quick.volume import BarScale, balance_scale, volume_scale
from xtouch_daemon.hardware.protocol import METER_MAX
from xtouch_daemon.live.messages import KeptApp
from xtouch_daemon.system import launch

CONNECTING = "Connecting to the sound server…"
NO_CONNECTION = "The mixer has no connection to the sound server."
WATCH_DELAY_MS = 300
"""
How long after a change the meters follow the strips in view: scrolling doesn't start and end a capture per row.
Not a delay that each change starts again: the daemon tells its state many times a second, which would hold it off
for good.
"""
SETTLE_MS = 30
"""
How long the rows wait for more changes after the sound server or the daemon changed: a switch of a channel comes as
several within a few ms (its choice, the output that goes, the one that comes, the default); the rows move once.
"""
STATUS_MS = 6000
"""How long a message of something that went wrong stays."""
EDITOR = [sys.executable, "-m", "xtouch_daemon", "gui"]
"""What *Open the editor* starts: the GUI of the same installation."""


ABOVE_UNITY_HELP = (
    "The bars of applications and devices end at 150\u00a0%. Off, they end at 100\u00a0%, "
    "or above while a volume is higher. Channels end at the max_volume of their strip."
)
"""The help of the switch for volumes above 100 %, in the settings."""


@dataclass(frozen=True)
class Key:
    """A key of the mixer: what the list of keys shows, and what the window binds (`action`)."""

    group: str
    shown: str
    """How the list writes the keys."""
    text: str
    """What they do."""
    action: str = ""
    """What `Mixer.trigger` does; empty for a key the controls take themselves (a volume bar, a name)."""
    keys: tuple[str, ...] = ()
    """The sequences the window binds (QML `Shortcut`), for an `action`."""


KEYS = (
    Key("Window", "Ctrl+M", "Compact rows", "compact", ("Ctrl+M",)),
    Key("Window", "Ctrl+T", "Keep on top", "on_top", ("Ctrl+T",)),
    Key("Window", "Ctrl++  Ctrl+−", "Zoom in, zoom out", "zoom_in", ("Ctrl++", "Ctrl+=")),
    Key("Window", "", "", "zoom_out", ("Ctrl+-",)),
    Key("Window", "Ctrl+0", "Zoom 100 %", "zoom_reset", ("Ctrl+0",)),
    Key("Window", "F1", "Settings and keys", "keys", ("F1",)),
    Key("Window", "Ctrl+Q", "Quit", "quit", ("Ctrl+Q",)),
    Key("On a volume bar", "← →  ↓ ↑", f"{STEP} % down, up (Shift: {FINE_STEP} %)"),
    Key("On a volume bar", "Page Down  Page Up", f"{PAGE_STEP} % down, up"),
    Key("On a volume bar", "Home  End", "0 %, 100 %"),
    Key("On a volume bar", "Wheel", f"{STEP} % (Shift: {FINE_STEP} %)"),
    Key("On a volume bar", "Drag", "From where it is, finer with Shift"),
    Key("On a volume bar", "Double-click", "Back to 100 %"),
    Key("On a row", "Click the name", "Details"),
    Key("On a row", "Drag the name", "Move it to another output or input"),
    Key("On a heading", "Click, Space, Enter", "Fold the section"),
)
"""
The keys of the mixer: the source of both the `Shortcut`s of the window and the list of keys in its settings, so the
two can't drift. An entry without `shown` binds a key that the entry before it lists.
"""


@dataclass
class MixerDeps:
    """What the mixer reaches outside of itself; tests give fakes."""

    backend: Callable[[], MixerBackend] | None
    """Makes the connection to the sound server (in its thread); None: the mixer has none."""
    live_socket: Path
    capturer: Capturer | None = None
    """Captures the meters; None: `pw-record`."""
    spawn: Callable[[list[str]], None] = launch.spawn_detached
    players: Callable[[], MediaPlayers] | None = None
    """Makes the media players of the session (MPRIS, in the thread of the connection); None: none."""
    clock: Callable[[], float] = time.time
    """Unix time, for how long a held application stays (QML counts down with the same clock)."""
    config_path: Callable[[], Path] | None = None
    """The configuration file whose `[boost]` the details of devices show and change; None: no boost."""


class Mixer(QObject):
    """See the module."""

    stripsChanged = pyqtSignal(arguments=[])
    statusChanged = pyqtSignal(arguments=[])
    levelsChanged = pyqtSignal(arguments=[])
    viewChanged = pyqtSignal(arguments=[])
    restart = pyqtSignal(arguments=[])
    """The window closes for a new zoom: the next one starts at once (see `app.run_mixer`)."""
    keysAsked = pyqtSignal(arguments=[])
    """F1: the window opens its settings, with the list of keys."""
    quitAsked = pyqtSignal(arguments=[])

    def __init__(self, deps: MixerDeps) -> None:  # noqa: PLR0915  # sets up all parts of the mixer
        super().__init__()
        self.deps = deps
        self.settings = MixerSettings()
        self.audio: AudioState = DISCONNECTED
        self.daemon: DaemonView | None = None
        self._collapsed = self.settings.collapsed
        self._folded = self.settings.folded
        self._homes: dict[str, str] = {}
        """The channel of each application seen with one: a held application stays under it."""
        self._holds = StreamHolds()
        self._paused: frozenset[str] = frozenset()
        """The names of the paused media players and their processes: they keep their applications held longer."""
        self._expanded: frozenset[str] = frozenset()
        self._apps: dict[str, str] = {}
        """The rows of applications shown last, with their application (`app_rows()`)."""
        """The rows whose details are open."""
        self._compact = self.settings.compact
        self._on_top = self.settings.on_top
        self._meters = self.settings.meters
        self._above = self.settings.above_unity
        self._unlocked = self.settings.unlocked
        """The applications and devices whose channels are unlocked (see `mixer_strips`)."""
        self._scales: dict[tuple[int, int, int], BarScale] = {}
        self._custom_scales: dict[str, BarScale] = {}
        """The scale of the bar of each custom channel's row, by its key: it writes values in the channel's units."""
        self._zoom = load_zoom()
        self.rezoom: float | None = None
        """The zoom the next window gets, None while the window closes for good."""
        self._status = CONNECTING
        self._levels: dict[str, int] = {}
        self._balance_scale = balance_scale(self)
        self._level_map: dict[str, int] = {}
        """The level of every strip, 0 for those not metered: complete for QML."""
        self._in_view: set[str] = set()
        self._strips = KeyedListModel(self)
        self._daemon_key: object = None
        self._kept: tuple[KeptApp, ...] | None = None
        """What the daemon kept at its last view (`DaemonView.kept`)."""
        """What of the daemon's view the strips show: a change of a meter on the control surface changes none."""
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.setInterval(STATUS_MS)
        self._status_timer.timeout.connect(self._clear_status)
        self._watch_timer = QTimer(self)
        self._watch_timer.setSingleShot(True)
        self._watch_timer.setInterval(WATCH_DELAY_MS)
        self._watch_timer.timeout.connect(self._watch_levels)
        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._hold)
        self._show_timer = QTimer(self)
        self._show_timer.setSingleShot(True)
        self._show_timer.setInterval(SETTLE_MS)
        self._show_timer.timeout.connect(self._show)
        self._wanted: dict[str, tuple[int | None, bool | None]] = {}
        """The volume and Mute set on a choice whose device isn't there (by its key): for the device when it comes."""
        self.connection: MixerAudio | None = None
        if deps.backend is not None:
            self.connection = MixerAudio(deps.backend, deps.capturer, deps.players)
            self.connection.changed.connect(self._audio_changed)
            self.connection.paused.connect(self._paused_came)
            self.connection.failed.connect(self._failed)
            self.connection.levels.connect(self._levels_came)
        else:
            self._status = NO_CONNECTION
        self.link = DaemonLink(deps.live_socket, self)
        self.link.changed.connect(self._daemon_changed)
        self.link.failed.connect(self._failed)
        self._boosts: dict[Direction, dict[str, float]] | None = None
        """The tables of `[boost]` of the file (with the changes not written yet); None without a file to change."""
        self._boost_config: str | None = None
        """The configuration of the daemon the boosts were read with."""
        self.boost_writer: BoostWriter | None = None
        if deps.config_path is not None:
            self.boost_writer = BoostWriter(deps.config_path, self)
            self.boost_writer.failed.connect(self._failed)

    def start(self) -> None:
        self._read_boosts()
        if self.connection is not None:
            self.connection.start()
        self.link.start()

    def stop(self) -> None:
        if self.boost_writer is not None:
            self.boost_writer.flush()
        self._watch_timer.stop()
        self._hold_timer.stop()
        self._show_timer.stop()
        self.link.stop()
        if self.connection is not None:
            self.connection.stop()

    # -- what QML shows -------------------------------------------------------------------------------------------

    @pyqtProperty(QObject, constant=True)
    def strips(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The strips of the sections shown, with a header per section (see `mixer_strips`): `key` and `row`."""
        return self._strips

    @pyqtProperty(bool, constant=True)
    def hasPlayers(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """Whether the mixer reaches the media players of the session: the icons of streams play and pause them."""
        return self.connection is not None and self.deps.players is not None

    @pyqtProperty("QVariantMap", notify=levelsChanged)
    def levels(self) -> dict[str, int]:  # pyright: ignore[reportRedeclaration]
        """The LEDs lit of the meter of each strip, as the device lights them (`looks.meter_leds`); 0: not metered."""
        return self._level_map

    @pyqtProperty(str, notify=statusChanged)
    def status(self) -> str:  # pyright: ignore[reportRedeclaration]
        """What the mixer says over its strips: connecting, or what went wrong last; "" while all is well."""
        return self._status

    @pyqtProperty(bool, notify=viewChanged)
    def compact(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """Low rows without their subtitles, the volume in percent and the tags: for a small window on top."""
        return self._compact

    @pyqtProperty(bool, notify=viewChanged)
    def keepOnTop(self) -> bool:  # pyright: ignore[reportRedeclaration]
        return self._on_top

    @pyqtProperty(bool, notify=viewChanged)
    def meters(self) -> bool:  # pyright: ignore[reportRedeclaration]
        return self._meters

    @pyqtProperty(bool, notify=viewChanged)
    def aboveUnity(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """Volumes above 100 %: the bars of streams and devices end at 150 %, else at 100 %."""
        return self._above

    @pyqtProperty(str, constant=True)
    def aboveUnityHelp(self) -> str:  # pyright: ignore[reportRedeclaration]
        return ABOVE_UNITY_HELP

    @pyqtSlot(int, int, int, result=QObject)  # pyright: ignore[reportArgumentType]
    def scaleFor(self, minimum: int, maximum: int, end: int) -> BarScale:
        """
        The scale of a volume bar that takes `minimum` to `maximum` % (a row's `minVolume` and `maxVolume`) and shows
        0 to `end` % (its group's `scaleEnd`), so 100 % stands at the same place in the group.
        """
        key = (minimum, maximum, end)
        scale = self._scales.get(key)
        if scale is None:
            scale = self._scales[key] = volume_scale(self, maximum, minimum, end)
            QQmlEngine.setObjectOwnership(scale, QQmlEngine.ObjectOwnership.CppOwnership)
        return scale

    @pyqtSlot(str, result=QObject)  # pyright: ignore[reportArgumentType]
    def customScale(self, key: str) -> BarScale:
        """
        The scale of the bar of a custom channel's row: the bar is its value in percent of its range, and the scale
        writes it in the channel's own units and `format` (`custom_text`), also where a drag is.
        """
        scale = self._custom_scales.get(key)
        if scale is None:
            text = partial(self._custom_text, key)
            scale = self._custom_scales[key] = BarScale(Range(0, 100, 100, 0, 100), text, 0, 100, self)
            QQmlEngine.setObjectOwnership(scale, QQmlEngine.ObjectOwnership.CppOwnership)
        return scale

    @pyqtProperty("QVariantList", constant=True)
    def keyGroups(self) -> list[dict[str, Any]]:  # pyright: ignore[reportRedeclaration]
        """The list of keys in the settings, by group: `title`, and its `keys` (`shown`, `text`)."""
        groups: dict[str, list[dict[str, str]]] = {}
        for key in KEYS:
            if key.shown:
                groups.setdefault(key.group, []).append({"shown": key.shown, "text": key.text})
        return [{"title": title, "keys": keys} for title, keys in groups.items()]

    @pyqtProperty("QVariantList", constant=True)
    def shortcuts(self) -> list[dict[str, Any]]:  # pyright: ignore[reportRedeclaration]
        """What the window binds: `keys` (the sequences) and the `action` that `trigger` does."""
        return [{"keys": list(key.keys), "action": key.action} for key in KEYS if key.action]

    @pyqtProperty(QObject, constant=True)
    def balanceScale(self) -> BarScale:  # pyright: ignore[reportRedeclaration]
        """The same for the bars of the balances, in percent of the way to a side."""
        return self._balance_scale

    @pyqtProperty("QVariantList", constant=True)
    def meterTones(self) -> list[str]:  # pyright: ignore[reportRedeclaration]
        """The color of each LED of a meter from the quiet end, the clip LED last: `low`, `mid`, `high`."""
        return list(METER_TONES)

    @pyqtProperty(str, constant=True)
    def zoomText(self) -> str:  # pyright: ignore[reportRedeclaration]
        """The zoom of the window, shared with the GUI, e.g. `125 %`."""
        return zoom_text(self._zoom)

    @pyqtSlot(bool, result="QVariantList")
    def windowSize(self, compact: bool) -> list[int]:
        """The size the window takes in a layout: the one it had last, else the first one of the layout."""
        size = self.settings.size(compact)
        if size is not None:
            return list(size)
        if compact:
            return [Size.MIXER_COMPACT_WIDTH, Size.MIXER_COMPACT_HEIGHT]
        return [Size.MIXER_WINDOW_WIDTH, Size.MIXER_WINDOW_HEIGHT]

    @pyqtSlot(float, result=str)  # pyright: ignore[reportArgumentType]
    def volumeText(self, percent: float) -> str:
        return volume_text(percent)

    @pyqtSlot(float, result=str)  # pyright: ignore[reportArgumentType]
    def decibelText(self, percent: float) -> str:
        return decibel_text(percent)

    @pyqtSlot(bool, int, int)
    def keepSize(self, compact: bool, width: int, height: int) -> None:
        self.settings.set_size(compact, width, height)

    # -- what QML does --------------------------------------------------------------------------------------------

    @pyqtSlot(str)
    def toggleSection(self, name: str) -> None:
        """Folds a section to its heading, or opens it again; the mixer remembers it."""
        section = Section(name)
        self._collapsed = self._collapsed ^ {section}
        self.settings.collapsed = self._collapsed
        self._show()

    @pyqtSlot(str)
    def toggleChannel(self, id: str) -> None:
        """Folds the rows under a channel, or shows them again; the mixer remembers it."""
        self._folded = self._folded ^ {id}
        self.settings.folded = self._folded
        self._show()

    @pyqtSlot(bool)
    def setCompact(self, on: bool) -> None:
        self._compact = on
        self.settings.compact = on
        self.viewChanged.emit()

    @pyqtSlot(bool)
    def setKeepOnTop(self, on: bool) -> None:
        self._on_top = on
        self.settings.on_top = on
        self.viewChanged.emit()

    @pyqtSlot(bool)
    def setMeters(self, on: bool) -> None:
        self._meters = on
        self.settings.meters = on
        self.viewChanged.emit()
        self._watch_levels()

    @pyqtSlot(bool)
    def setAboveUnity(self, on: bool) -> None:
        self._above = on
        self.settings.above_unity = on
        self.viewChanged.emit()
        self._show()

    @pyqtSlot(str)
    def trigger(self, action: str) -> None:
        """A key of the window (`KEYS`)."""
        match action:
            case "compact":
                self.setCompact(not self._compact)
            case "on_top":
                self.setKeepOnTop(not self._on_top)
            case "zoom_in":
                self.zoomBy(1)
            case "zoom_out":
                self.zoomBy(-1)
            case "zoom_reset":
                self.zoomBy(0)
            case "keys":
                self.keysAsked.emit()
            case "quit":
                self.quitAsked.emit()
            case _:
                pass

    @pyqtSlot(str)
    def toggleChannels(self, key: str) -> None:
        """Unlocks the channels of a row (a bar per channel), or locks them; remembered per application or device."""
        row = self._row(key)
        if row is None or not row["lockKey"]:
            return
        self._unlocked = self._unlocked ^ {row["lockKey"]}
        self.settings.unlocked = self._unlocked
        self._show()

    @pyqtSlot(str, int, int)
    def setChannelVolume(self, key: str, index: int, percent: int) -> None:
        """The volume of one channel of a row (an unlocked one), the others stay."""
        row = self._row(key)
        if row is None or not row["hasChannels"]:
            return
        values = channel_volumes(tuple(row["channels"]), index, percent, row["maxVolume"])
        self._change(Change(self._target(key), Control.CHANNELS, values))

    @pyqtSlot(str, int)
    def setVolume(self, key: str, percent: int) -> None:
        row = self._row(key)
        if row is not None and row["custom"]:
            # the value of a custom channel: the bar is its range
            low, high = float(row["valueMin"]), float(row["valueMax"])
            self._change(Change(key, Control.VALUE, round(low + (high - low) * max(0, min(100, percent)) / 100, 6)))
            return
        percent = max(0, min(int(row["maxVolume"]) if row is not None else MAX_VOLUME, percent))
        if not self._want(key, volume=percent):
            self._change(Change(self._target(key), Control.VOLUME, percent))

    @pyqtSlot(str, str)
    def press(self, key: str, button: str) -> None:
        """A button of a custom channel (`buttons` of its row): does what its press on the strip does."""
        self._change(Change(key, Control.PRESS, button))

    @pyqtSlot(str)
    def playPause(self, key: str) -> None:
        """
        The icon of a stream's row (`s:<index>`) or of a held application's (`a:<app>`): its media player plays or
        pauses.
        """
        streams = tuple(stream for stream in self.audio.streams if f"s:{stream.index}" == key)
        streams += tuple(held.stream for held in self._holds.held if f"a:{held.app}" == key)
        if self.connection is not None:
            self.connection.play_pause(streams)

    @pyqtSlot(str)
    def toggleMute(self, key: str) -> None:
        row = self._row(key)
        if row is not None and not self._want(key, muted=not row["muted"]):
            self._change(Change(self._target(key), Control.MUTE, not row["muted"]))

    @pyqtSlot(str, result="QVariantMap")  # pyright: ignore[reportArgumentType]
    def holdTimer(self, key: str) -> dict[str, float | str]:
        """The time left of a held row (`a:<app>`): its share, milliseconds and badge (`mixer_holds.hold_timer`)."""
        held = next((h for h in self._holds.held if f"a:{h.app}" == key), None)
        if held is None:
            return {"share": 0.0, "ms": 0.0, "text": "", "tip": ""}
        return hold_timer(held, self.deps.clock())

    @pyqtSlot(str, float)
    def setBalance(self, key: str, balance: float) -> None:
        self._change(Change(self._target(key), Control.BALANCE, max(-1.0, min(1.0, balance))))

    @pyqtSlot(str)
    def makeDefault(self, key: str) -> None:
        """Makes an output or input the default; on a choice of a channel, switches the channel to it."""
        row = self._row(key)
        if row is not None and row["choiceOf"]:
            if row["canChoose"]:
                self._change(Change(row["choiceOf"], Control.CHOOSE, row["title"]))
            return
        self._change(Change(key, Control.DEFAULT))

    @pyqtSlot(str, str, str)
    def pick(self, key: str, control: str, value: str) -> None:
        """A choice of a strip: `target`, `port`, `profile`, `choose` or `loudness_profile`."""
        self._change(Change(self._target(key), Control(control), value))

    @pyqtSlot(str, int)
    def setBoost(self, key: str, decibels: int) -> None:
        """
        The boost of the output or input of the row (of a choice: its device), in `[boost]` of the file (see
        `gui.domain.boost_file`).
        """
        kind, _, name = self._target(key).partition(":")
        if self.boost_writer is None or self._boosts is None or kind not in ("o", "i"):
            return
        direction = Direction.OUTPUT if kind == "o" else Direction.INPUT
        device = self.audio.device(direction, name)
        if device is None:
            return
        others = tuple((each.name, each.description) for each in self.audio.devices(direction) if each.name != name)
        decibels = max(0, min(20, decibels))
        self._boosts[direction] = boost_file.changed(
            self._boosts.get(direction, {}), name, device.description, others, decibels
        )
        self.boost_writer.set(direction, name, device.description, others, decibels)
        self._show_soon()

    @pyqtSlot(str)
    def toggleLoudness(self, key: str) -> None:
        """
        Even loudness of a channel on or off, through the daemon; a channel without `loudness` in the file gets
        `loudness = "on"` there, which the daemon loads.
        """
        row = self._row(key)
        if row is None:
            return
        if row["loudnessInFile"]:
            self._change(Change(key, Control.LOUDNESS, not row["loudness"]))
        elif self.deps.config_path is not None and key.startswith("c:"):
            try:
                boost_file.write_loudness(self.deps.config_path(), key.removeprefix("c:"))
            except (ConfigError, OSError) as e:
                self._failed(f"Even loudness is not saved: {e}")

    @pyqtSlot(str)
    def toggleDetails(self, key: str) -> None:
        """Opens the details of a row (port, card, even loudness, balance, decibels), or closes them."""
        self._expanded = self._expanded ^ {key}
        self._show()

    @pyqtSlot(str, int)
    def pickRoute(self, key: str, index: int) -> None:
        """An entry of the dropdown of a row: where it plays to, or a choice of a channel."""
        row = self._row(key)
        if row is None or not row["routeControl"] or not 0 <= index < len(row["routeItems"]):
            return
        value = str(row["routeItems"][index]["value"])
        if value and index != row["routeIndex"]:
            self.pick(key, str(row["routeControl"]), value)

    @pyqtSlot(str, str, int)
    def pickIndex(self, key: str, control: str, index: int) -> None:
        """An entry of a dropdown of the details: `port`, `profile` or `loudness_profile`, by its index."""
        row = self._row(key)
        if row is None:
            return
        items = {"port": row["ports"], "profile": row["profiles"], "loudness_profile": row["loudnessProfiles"]}[control]
        if 0 <= index < len(items):
            value = items[index]["value"] if isinstance(items[index], dict) else items[index]
            self.pick(key, control, str(value))

    @pyqtSlot(str, str, result=bool)  # pyright: ignore[reportArgumentType]
    def canDrop(self, key: str, onto: str) -> bool:
        """Whether the strip of `key` can be dropped onto the one of `onto`: a stream onto an output, ..."""
        row, target = self._row(key), self._row(onto)
        return row is not None and target is not None and row["drag"] != "" and row["drag"] == target["drop"]

    @pyqtSlot(str, str)
    def drop(self, key: str, onto: str) -> None:
        """A stream dropped onto an output plays there, a recording dropped onto an input records it."""
        if self.canDrop(key, onto):
            self._change(Change(key, Control.TARGET, self._target(onto).partition(":")[2]))

    @pyqtSlot(str, bool)
    def showing(self, key: str, shown: bool) -> None:
        """A strip came into view, or went out of it: its meter follows after a moment."""
        if shown:
            self._in_view.add(key)
        else:
            self._in_view.discard(key)
        self._watch_soon()

    @pyqtSlot(int)
    def zoomBy(self, steps: int) -> None:
        """A zoom level up or down (0: back to 100 %): the window starts again in it, as the GUI does."""
        zoom = zoom_step(self._zoom, steps) if steps else 1.0
        if zoom != self._zoom:
            save_zoom(zoom)
            self.rezoom = zoom
            self.restart.emit()

    @pyqtSlot()
    def openEditor(self) -> None:
        self.deps.spawn(EDITOR)

    # -- inside ---------------------------------------------------------------------------------------------------

    def _target(self, key: str) -> str:
        """Where the changes of a row go: the device of a choice (`x:`), else the row itself."""
        if key.startswith("x:"):
            row = self._row(key)
            return str(row["device"]) if row is not None else ""
        return key

    def _row(self, key: str) -> dict[str, Any] | None:
        return next((dict(values) for k, values in self._strips.rows if k == key), None)

    def _custom_text(self, key: str, percent: float) -> str:
        row = self._row(key)
        return custom_text(percent, row) if row is not None and row["custom"] else ""

    def _change(self, change: Change) -> None:
        act = act_of(change)
        if act is not None:
            self.link.act(act)
            return
        write = write_of(change, self.audio)
        if write is not None and self.connection is not None:
            self.connection.submit(change.slot, write)

    def _audio_changed(self, state: AudioState) -> None:
        self.audio = state
        if state.connected and self._status in (CONNECTING, LOST):
            self._set_status("")
        self._hold()

    def _paused_came(self, names: frozenset[str]) -> None:
        if names != self._paused:
            self._paused = names
            self._hold()

    def _hold(self) -> None:
        """Holds the applications whose streams went (see `mixer_holds`), sets what was changed on them meanwhile."""
        now = self.deps.clock()
        streams = [stream for stream in self.audio.streams if not stream.event] if self.audio.connected else []
        kept = self.daemon.kept if self.daemon is not None else None
        for apply in self._holds.update(streams, self._paused, now, kept):
            if apply.volume is not None:
                self._change(Change(f"s:{apply.index}", Control.VOLUME, apply.volume))
            if apply.muted is not None:
                self._change(Change(f"s:{apply.index}", Control.MUTE, apply.muted))
        self._show_soon()
        self._hold_soon(now)

    def _hold_soon(self, now: float) -> None:
        deadline = self._holds.deadline()
        if deadline is None:
            self._hold_timer.stop()
        else:
            self._hold_timer.start(max(0, math.ceil((deadline - now) * 1000)))

    def _want(self, key: str, volume: int | None = None, muted: bool | None = None) -> bool:
        """
        A change of a held application (`a:<app>`): for its next stream; its time starts again. A change of a choice
        whose device isn't there: for the device when it comes.
        """
        kind, _, app = key.partition(":")
        if kind == "x" and not self._target(key):
            old_volume, old_muted = self._wanted.get(key, (None, None))
            self._wanted[key] = (old_volume if volume is None else volume, old_muted if muted is None else muted)
            self._show()
            return True
        if kind != "a":
            return False
        now = self.deps.clock()
        if self._holds.want(app, now, volume=volume, muted=muted):
            self._show()
            self._hold_soon(now)
        return True

    def _daemon_changed(self, view: DaemonView | None) -> None:
        self.daemon = view
        if self.connection is not None:
            self.connection.hide_streams(view.hide_streams if view is not None else "filters")
            self.connection.smooth_meters(view.meter_smoothing if view is not None else DEFAULT_SMOOTHING)
        config = view.config if view is not None else None
        if config != self._boost_config:
            # another file, or the same one changed: its boosts (the note under them follows the daemon too)
            self._boost_config = config
            self._read_boosts()
            self._show_soon()
        if view is None or view.kept != self._kept:
            # what the daemon keeps changed: the held rows follow
            self._kept = None if view is None else view.kept
            self._hold()
        key = _strips_key(view)
        if key != self._daemon_key:
            self._daemon_key = key
            self._show_soon()

    def _read_boosts(self) -> None:
        if self.deps.config_path is not None and (self.boost_writer is None or not self.boost_writer.waiting):
            self._boosts = boost_file.read(self.deps.config_path())

    def _failed(self, message: str) -> None:
        self._set_status(message)
        self._status_timer.start()

    def _set_status(self, message: str) -> None:
        if message != self._status:
            self._status = message
            self.statusChanged.emit()

    def _clear_status(self) -> None:
        if self.audio.connected:
            self._set_status("")

    def _levels_came(self, levels: dict[str, int]) -> None:
        if levels != self._levels:
            self._levels = levels
            self._map_levels()

    def _map_levels(self) -> None:
        mapped = {key: meter_leds(self._levels.get(key, 0)) for key in self._strips.keys()}  # noqa: SIM118 (a model, not a dict)
        # the meter of a custom channel: the level the daemon tells, no capture
        for key, row in self._strips.rows:
            if row["level"] >= 0:
                mapped[key] = meter_leds(round(row["level"] * METER_MAX))
        if mapped != self._level_map:
            self._level_map = mapped
            self.levelsChanged.emit()

    def _show(self) -> None:
        keys = set(self._strips.keys())
        apps = app_rows(self.audio, self._holds.held)
        # the row of an application changes its key with a pause or a play: its details stay open
        expanded = carry_expanded(self._expanded, self._apps, apps)
        self._apps = apps
        self._expanded = frozenset(key for key in expanded if key in keys or key in apps or not keys)
        self._homes = stream_homes(self.audio, self.daemon, self._homes)
        self._show_timer.stop()
        strips = mixer_strips(
            self.audio,
            self.daemon,
            self._collapsed,
            self._expanded,
            self._holds.held,
            self._folded,
            self._homes,
            self._wanted,
            self._unlocked,
            self._above,
            self._boosts,
        )
        self._strips.show(strips)
        self._carry(dict(strips))
        self._map_levels()
        self.stripsChanged.emit()
        self._watch_soon()

    def _show_soon(self) -> None:
        """
        The rows after the sound server or the daemon changed, once the changes of a moment are in: a switch of a
        channel comes as several (its choice, the device that goes, the one that comes, the default).
        """
        if not self._show_timer.isActive():
            self._show_timer.start()

    def _carry(self, rows: dict[str, dict[str, Any]]) -> None:
        """Sets what was set on a choice while its device wasn't there, once the device is (see `_want`)."""
        for key, (volume, muted) in list(self._wanted.items()):
            row = rows.get(key)
            if row is None or not row["device"]:
                continue
            del self._wanted[key]
            if volume is not None:
                self._change(Change(row["device"], Control.VOLUME, volume))
            if muted is not None:
                self._change(Change(row["device"], Control.MUTE, muted))

    def _watch_soon(self) -> None:
        if not self._watch_timer.isActive():
            self._watch_timer.start()

    def _watch_levels(self) -> None:
        if self.connection is None:
            return
        keys = self._in_view & set(self._strips.keys()) if self._meters else set()
        targets = {key: level_targets(self._target(key), self.audio, self.daemon) for key in sorted(keys)}
        self.connection.watch_levels({key: wanted for key, wanted in targets.items() if wanted})
        if not self._meters and self._levels:
            self._levels = {}
            self._map_levels()


def _strips_key(view: DaemonView | None) -> object:
    """What of the daemon's view the strips depend on: all but the meters of the control surface."""
    if view is None:
        return None
    return (
        view.channels,
        tuple(sorted(view.shown.items())),
        view.connected,
        view.acts,
        view.mixes,
        tuple((s.text, s.color) for s in view.strips),
    )
