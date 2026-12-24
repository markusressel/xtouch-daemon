"""
The messages of the live view as lines of JSON. A line of another version, or one that can't be read, is skipped.
"""

import dataclasses
import json
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from xtouch_daemon.hardware import protocol
from xtouch_daemon.live.messages import (
    STREAM_VERSION,
    VERSION,
    Act,
    ButtonView,
    ChannelView,
    EndLog,
    EndPreview,
    EndTest,
    FailingPart,
    ForgetDevice,
    Glide,
    HoldReason,
    HoldView,
    HomeAssistantState,
    KeepPreview,
    KeepTest,
    KeptApp,
    KnownDevice,
    KnownDevices,
    LogEntry,
    LogLines,
    MetersChanged,
    MqttState,
    PartChanged,
    Pending,
    Play,
    Reload,
    Reply,
    Request,
    SetMode,
    SetOverride,
    SetSleep,
    SlotsState,
    SlotView,
    Snapshot,
    StartPreview,
    StartStream,
    StartTest,
    StateView,
    StreamEvent,
    StreamSnapshot,
    StripChanged,
    StripState,
    TwinView,
    VoipClient,
    VoipState,
    WatchLog,
)
from xtouch_daemon.slots.outcomes import Situation


def _sets(value: object) -> list[Any]:
    """A set as JSON: a list in order (the names of a `Situation`)."""
    if isinstance(value, frozenset | set):
        return sorted(value)  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    raise TypeError(f"{type(value).__name__} is not JSON")


def encode(snapshot: Snapshot) -> bytes:
    return json.dumps({"version": VERSION, **asdict(snapshot)}, separators=(",", ":"), default=_sets).encode() + b"\n"


def decode(line: bytes) -> Snapshot | None:
    """
    A snapshot of the daemon, None for a line of another version or a reply. Raises ValueError (or KeyError) for a
    line that is neither.
    """
    message = decode_message(line)
    return message if isinstance(message, Snapshot) else None


def encode_known(known: KnownDevices) -> bytes:
    """
    The devices the daemon remembers, one line for every client. Their volumes go apart (`volumes`, in the same order):
    a client from before them builds a `KnownDevice` of the fields it knows, and ignores `volumes`.
    """
    devices = [asdict(device) for device in known.devices]
    volumes = [[device.pop("volume"), device.pop("muted")] for device in devices]
    return json.dumps({"known_devices": devices, "volumes": volumes}, separators=(",", ":")).encode() + b"\n"


def encode_log(lines: LogLines) -> bytes:
    """Records of the log, one line for a client that watches it."""
    data = {"log": [asdict(entry) for entry in lines.entries], "backlog": lines.backlog}
    return json.dumps(data, separators=(",", ":")).encode() + b"\n"


def decode_message(line: bytes) -> Snapshot | Reply | TwinView | KnownDevices | LogLines | StreamEvent | None:
    """
    A line of the daemon: a snapshot, a reply, the view of a twin, the devices it remembers, records of its log or an
    event of the stream; None for a snapshot or a stream of another version.
    """
    data = json.loads(line)
    if "log" in data:
        return LogLines(tuple(LogEntry(**entry) for entry in data["log"]), bool(data.get("backlog", False)))
    if "known_devices" in data:
        volumes = data.get("volumes") or [[None, None]] * len(data["known_devices"])
        return KnownDevices(
            tuple(
                KnownDevice(**device, volume=volume, muted=muted)
                for device, (volume, muted) in zip(data["known_devices"], volumes, strict=False)
            )
        )
    if "reply" in data:
        return Reply(data["reply"], bool(data["ok"]), str(data.get("message", "")), data.get("code"), data.get("data"))
    if "twin" in data:
        twin = data["twin"]
        slots = _slots(twin["slots"])
        assert slots is not None, "a twin always has slots"
        return TwinView(twin["config"], _strips(twin["strips"]), slots)
    if "stream" in data:
        return _stream_event(data)
    if data.get("version") != VERSION:
        return None
    return _snapshot(data)


def _optional[T](decode: Callable[[Any], T]) -> Callable[[Any], T | None]:
    return lambda value: None if value is None else decode(value)


_FIELDS: dict[str, Callable[[Any], Any]] = {
    "strips": lambda value: _strips(value),
    "mqtt_state": _optional(lambda value: MqttState(**value)),
    "features": tuple,
    "voip": lambda value: _voip(value),
    "slots": lambda value: _slots(value),
    # a daemon of 0.2.0 has no test, nor device_plugged, nor homeassistant
    "test": bool,
    "device_plugged": bool,
    "homeassistant": _optional(lambda value: HomeAssistantState(**value)),
    "sounding": tuple,
    "broken_touch": tuple,
    "stuck_touch": tuple,
    "meter_smoothing": tuple,
    # a daemon before 0.8.0 tells no channels
    "channels": lambda value: tuple(_channel(channel) for channel in value),
    "last_good": bool,
    "asleep": bool,
    "failing": lambda value: tuple(FailingPart(**part) for part in value),
}
"""How the fields of a `Snapshot` are read that aren't plain JSON. One a daemon doesn't send keeps its default."""
_SNAPSHOT_FIELDS = tuple(dataclasses.fields(Snapshot))


def _snapshot_fields(data: dict[str, Any]) -> dict[str, Any]:
    """The fields of a `Snapshot` in `data`, read; those of a newer daemon that this one doesn't know are left out."""
    return {
        field.name: _FIELDS.get(field.name, _plain)(data[field.name])
        for field in _SNAPSHOT_FIELDS
        if field.name in data
    }


def _plain(value: Any) -> Any:
    return value


def _snapshot(data: dict[str, Any]) -> Snapshot:
    """A snapshot. Raises KeyError for one without a field that has no default."""
    for field in _SNAPSHOT_FIELDS:
        if field.name not in data and field.default is dataclasses.MISSING:
            raise KeyError(field.name)
    return Snapshot(**_snapshot_fields(data))


def encode_event(event: StreamEvent) -> bytes:
    """An event of the stream (see `live.stream`), one line, the same for every client that streams."""
    head: dict[str, Any] = {"version": STREAM_VERSION, "generation": event.generation, "seq": event.seq}
    match event:
        case StreamSnapshot():
            data = {"stream": "snapshot", **head, "snapshot": asdict(event.snapshot)}
        case StripChanged():
            data = {"stream": "strip", **head, "index": event.index, "strip": asdict(event.strip)}
        case MetersChanged():
            data = {"stream": "meters", **head, "meters": event.meters}
        case PartChanged():
            data = {"stream": "part", **head, "part": event.part, "fields": event.fields}
    return json.dumps(data, separators=(",", ":"), default=_jsonable).encode() + b"\n"


def _jsonable(value: object) -> Any:
    """A value of a part as JSON: a dataclass as an object, a set as a list in order."""
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    return _sets(value)


def _stream_event(data: dict[str, Any]) -> StreamEvent | None:
    """An event of the stream; None for one of a version or kind this client doesn't know."""
    if data.get("version") != STREAM_VERSION:
        return None
    generation, seq = str(data["generation"]), int(data["seq"])
    match data["stream"]:
        case "snapshot":
            return StreamSnapshot(generation, seq, _snapshot(data["snapshot"]))
        case "strip":
            return StripChanged(generation, seq, int(data["index"]), _strips([data["strip"]])[0])
        case "meters":
            return MetersChanged(generation, seq, tuple((int(level), at) for level, at in data["meters"]))
        case "part":
            return PartChanged(generation, seq, str(data["part"]), _snapshot_fields(data["fields"]))
        case _:
            return None


def _channel(value: dict[str, Any]) -> ChannelView:
    # an older daemon tells only the choices
    return ChannelView(
        value["id"],
        tuple(value["choices"]),
        tuple(value["available"]),
        value["choice"],
        bool(value["choosing"]),
        value.get("kind", ""),
        value.get("label", ""),
        value.get("color", ""),
        value.get("volume"),
        value.get("muted"),
        tuple(value.get("devices", ())),
        tuple(value.get("streams", ())),
        value.get("loudness"),
        value.get("loudness_profile"),
        # a daemon before the tree of the mixer tells neither
        value.get("name", ""),
        tuple(value.get("choice_devices", ())),
        tuple(value.get("choice_patterns", ())),
        # a daemon before custom channels in the mixer tells none of these
        value.get("value"),
        float(value.get("value_min", 0.0)),
        float(value.get("value_max", 1.0)),
        value.get("value_text", ""),
        value.get("level"),
        tuple(_button(button) for button in value.get("buttons", ())),
        # a daemon before the switch of the mixer for volumes above 100 % doesn't tell it
        int(value.get("max_volume", 150)),
        int(value.get("min_volume", 0)),
        # a daemon before boosts doesn't tell them
        value.get("boost"),
        # a daemon before the scale of custom channels in the mixer doesn't tell it
        value.get("value_format", ""),
        # a daemon before descriptions of custom channels doesn't tell it
        value.get("description", ""),
        # a daemon before long labels doesn't tell them
        value.get("long_label", ""),
        value.get("channel_long_label", ""),
        tuple(value.get("choice_long_labels", ())),
        # a daemon before choices with a port doesn't tell them
        tuple(value.get("choice_ports", ())),
    )


def _button(value: dict[str, Any]) -> ButtonView:
    # by name: what a newer daemon adds is left out
    return ButtonView(value["name"], value.get("tip", ""), value.get("led", "off"), value.get("label", ""))


def _strips(values: list[dict[str, Any]]) -> tuple[StripState, ...]:
    return tuple(
        StripState(
            color=strip["color"],
            text=(strip["text"][0], strip["text"][1]),
            leds=dict(strip["leds"]),
            ring=strip["ring"],
            ring_mode=strip["ring_mode"],
            fader=strip["fader"],
            touched=strip["touched"],
            meter=strip["meter"],
            meter_at=strip["meter_at"],
            glide=None if strip["glide"] is None else Glide(**strip["glide"]),
            ring_center=bool(strip.get("ring_center", False)),
            # a daemon before 0.3.0 does not tell
            controls=None if (controls := strip.get("controls")) is None else dict(controls),
            name=strip.get("name"),
        )
        for strip in values
    )


def encode_twin(view: TwinView) -> bytes:
    """The view of a twin, one line for its client."""
    return json.dumps({"twin": asdict(view)}, separators=(",", ":"), default=_sets).encode() + b"\n"


def _slots(value: dict[str, Any] | None) -> SlotsState | None:
    if value is None:
        return None
    return SlotsState(
        value["mode"],
        value["mode_pick"],
        tuple(
            SlotView(**{**slot, "why": tuple(slot["why"]), "hold": _hold(slot.get("hold"))}) for slot in value["slots"]
        ),
        tuple(
            StateView(
                **{
                    **state,
                    "history": tuple((moment, on) for moment, on in state.get("history", ())),
                    "pending": _pending(state.get("pending")),
                }
            )
            for state in value["states"]
        ),
        {pool: tuple(members) for pool, members in value["waiting"].items()},
        _situation(value["now"]) if value.get("now") is not None else None,
        tuple(view for hold in value.get("holds", ()) if (view := _hold(hold)) is not None),
        tuple(KeptApp(**kept) for kept in value.get("kept", ())),
    )


def _pending(value: dict[str, Any] | None) -> Pending | None:
    return None if value is None else Pending(**value)


def _hold(value: dict[str, Any] | None) -> HoldView | None:
    if value is None:
        return None
    reasons = tuple(HoldReason(**reason) for reason in value.get("reasons", ()))
    return HoldView(value["subject"], value["present"], reasons, _pending(value.get("pending")))


def _voip(value: dict[str, Any] | None) -> VoipState | None:
    if value is None:
        return None
    return VoipState(
        value["provider"],
        value["connected"],
        value["client"],
        value["channel"],
        value["participants"],
        tuple(value["names"]),
        tuple(value["ids"]),
        tuple(VoipClient(**client) for client in value.get("clients", ())),
    )


def encode_reply(reply: Reply) -> bytes:
    data: dict[str, Any] = {"reply": reply.kind, "ok": reply.ok, "message": reply.message}
    if reply.code is not None:
        data["code"] = reply.code
    if reply.data is not None:
        data["data"] = reply.data
    return json.dumps(data).encode() + b"\n"


_REQUEST_NAMES: dict[type, str] = {
    StartPreview: "preview",
    KeepPreview: "keep_preview",
    EndPreview: "end_preview",
    SetMode: "mode",
    SetOverride: "override",
    Reload: "reload",
    SetSleep: "sleep",
    Act: "act",
    Play: "play",
    ForgetDevice: "forget_device",
    StartTest: "test",
    KeepTest: "keep_test",
    EndTest: "end_test",
    WatchLog: "watch_log",
    EndLog: "end_log",
    StartStream: "stream",
}

_EVENTS: dict[str, type] = {
    "fader_moved": protocol.FaderMoved,
    "fader_touched": protocol.FaderTouched,
    "button_pressed": protocol.ButtonPressed,
    "encoder_turned": protocol.EncoderTurned,
    "encoder_pressed": protocol.EncoderPressed,
}
"""The events a `Play` carries, by their names on the wire."""
_EVENT_NAMES = {kind: name for name, kind in _EVENTS.items()}


def encode_request(request: Request) -> bytes:
    data: dict[str, Any] = {"request": _REQUEST_NAMES[type(request)]}
    if isinstance(request, StartPreview):
        data |= {"config": request.config, "on_device": request.on_device}
        if request.situation is not None:
            data["situation"] = _situation_data(request.situation)
    elif isinstance(request, SetMode):
        data["mode"] = request.mode
    elif isinstance(request, SetOverride):
        data |= {"state": request.state, "value": request.value}
    elif isinstance(request, Act):
        data |= {"target": request.target, "action": request.action, "args": request.args}
    elif isinstance(request, SetSleep):
        data["on"] = request.on
    elif isinstance(request, StartStream):
        data["version"] = request.version
    elif isinstance(request, ForgetDevice):
        data |= {"name": request.name, "direction": request.direction}
    elif isinstance(request, Play):
        data |= {"event": _EVENT_NAMES[type(request.event)], "preview": request.preview} | asdict(request.event)
    return json.dumps(data).encode() + b"\n"


def decode_request(line: bytes) -> Request:  # noqa: C901  # a dispatch: one case per request
    """A request of a client. Raises ValueError for a line that is none."""
    try:
        data = json.loads(line)
    except json.JSONDecodeError as e:
        raise ValueError(f"not JSON ({e})") from e
    match data:
        case {"request": "preview", "config": str() | None as config}:
            situation = data.get("situation")
            # a GUI of 0.1.0 previews on the device only
            on_device = data.get("on_device", True)
            if not isinstance(on_device, bool):
                raise ValueError("on_device is no boolean")
            return StartPreview(config, None if situation is None else _situation(situation), on_device)
        case {"request": "keep_preview"}:
            return KeepPreview()
        case {"request": "test"}:
            return StartTest()
        case {"request": "keep_test"}:
            return KeepTest()
        case {"request": "end_test"}:
            return EndTest()
        case {"request": "end_preview"}:
            return EndPreview()
        case {"request": "watch_log"}:
            return WatchLog()
        case {"request": "end_log"}:
            return EndLog()
        case {"request": "stream"}:
            version = data.get("version", STREAM_VERSION)
            if not isinstance(version, int):
                raise ValueError("version is no number")
            return StartStream(version)
        case {"request": "mode", "mode": str(mode)}:
            return SetMode(mode)
        case {"request": "reload"}:
            return Reload()
        case {"request": "sleep", "on": bool() | None as on}:
            return SetSleep(on)
        case {"request": "override", "state": str(state), "value": str(value)}:
            return SetOverride(state, value)
        case {"request": "act", "target": str(target), "action": str(action)}:
            args = data.get("args", {})
            if not isinstance(args, dict):
                raise ValueError("args is no object")
            return Act(target, action, args)
        case {"request": "forget_device", "name": str(name), "direction": "output" | "input" as direction}:
            return ForgetDevice(name, direction)
        case {"request": "play", "event": str(name), "strip": int(strip)} if name in _EVENTS:
            if not 0 <= strip < protocol.STRIPS:
                raise ValueError(f"no strip {strip}")
            return Play(_play_event(name, strip, data), bool(data.get("preview", False)))
        case _:
            raise ValueError("unknown")


def _situation_data(situation: Situation) -> dict[str, Any]:
    return {
        "mode": situation.mode,
        "on": sorted(situation.on),
        "flipped": sorted(situation.flipped),
        "people": situation.people,
        "apps": situation.apps,
        "devices": situation.devices,
    }


def _situation(value: Any) -> Situation:
    """The situation of a `StartPreview`. Raises ValueError for one that doesn't fit."""
    match value:
        case {
            "mode": str(mode),
            "on": [*on],
            "flipped": [*flipped],
            "people": int(people),
            "apps": int(apps),
            "devices": int(devices),
        } if all(isinstance(name, str) for name in [*on, *flipped]) and min(people, apps, devices) >= 0:
            return Situation(mode, frozenset(on), frozenset(flipped), people, apps, devices)
        case _:
            raise ValueError("not a situation")


def _play_event(name: str, strip: int, data: dict[str, Any]) -> protocol.StripEvent:
    """The event of a `Play` request. Raises ValueError for one that doesn't fit."""
    match name, data:
        case "fader_moved", {"value": int(value)} if 0 <= value <= protocol.FADER_MAX:
            return protocol.FaderMoved(strip, value)
        case "fader_touched", {"touched": bool(touched)}:
            return protocol.FaderTouched(strip, touched)
        case "button_pressed", {"button": int(button), "pressed": bool(pressed)} if button in set(protocol.Button):
            return protocol.ButtonPressed(strip, protocol.Button(button), pressed)
        case "encoder_turned", {"steps": int(steps)}:
            return protocol.EncoderTurned(strip, steps)
        case "encoder_pressed", {"pressed": bool(pressed)}:
            return protocol.EncoderPressed(strip, pressed)
        case _:
            raise ValueError(f"not a {name} event")
