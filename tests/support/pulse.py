"""
A pulsectl connection for the tests: the parts of `pulsectl_asyncio.PulseAsync` the backend uses, with sinks, sources,
cards and streams made like pulsectl's.
"""

import asyncio
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pulsectl

from xtouch_daemon.audio.pulse import PA_INVALID_INDEX

# what pulsectl reports (its enum has its values as dynamic attributes)
RUNNING = pulsectl.PulseStateEnum["running"]
SUSPENDED = pulsectl.PulseStateEnum["suspended"]


def volume(*values: float) -> SimpleNamespace:
    return SimpleNamespace(values=list(values))


def sink(
    index: int,
    name: str,
    description: str = "",
    state: Any = SUSPENDED,
    values=(0.5, 0.5),
    mute=0,
    card=PA_INVALID_INDEX,
    channels: tuple[str, ...] | None = None,
):
    # a channel for each volume
    if channels is None:
        channels = ("front-left", "front-right")[: len(values)]
    return SimpleNamespace(
        index=index,
        name=name,
        description=description,
        state=state,
        volume=volume(*values),
        mute=mute,
        card=card,
        channel_list=list(channels),
    )


def profile(name: str, description: str = "") -> SimpleNamespace:
    return SimpleNamespace(name=name, description=description)


def card(index: int, name: str, active: str, *profiles: SimpleNamespace, description: str = "") -> SimpleNamespace:
    return SimpleNamespace(
        index=index,
        name=name,
        proplist={"device.description": description} if description else {},
        profile_list=list(profiles),
        profile_active=next(p for p in profiles if p.name == active),
    )


def source(index: int, name: str, monitor_of_sink: int | None = PA_INVALID_INDEX, state: Any = SUSPENDED):
    info = sink(index, name, name.upper(), state)
    info.monitor_of_sink = monitor_of_sink
    return info


def sink_input(
    index: int, properties: dict[str, str], name: str = "", corked=0, values=(0.6, 0.6), mute=0, sink: int = 2
):
    return SimpleNamespace(
        index=index,
        sink=sink,
        name=name,
        proplist=properties,
        corked=corked,
        volume=volume(*values),
        mute=mute,
        channel_list=["front-left", "front-right"][: len(values)],
    )


def source_output(index: int, source: int, properties: dict[str, str], name: str = "", corked=0):
    return SimpleNamespace(index=index, source=source, name=name, proplist=properties, corked=corked)


class FakePulse:
    """The parts of pulsectl_asyncio.PulseAsync the backend uses."""

    def __init__(self) -> None:
        self.server = SimpleNamespace(default_sink_name="speaker", default_source_name="mic")
        self.sinks = [
            sink(1, "speaker", "Speaker", RUNNING, card=30),
            sink(2, "buds", "", values=(0.8, 0.4), mute=1),
        ]
        self.cards = [
            card(
                30,
                "onboard",
                "analog",
                profile("analog", "Analog Output"),
                profile("digital", "Digital Output"),
                description="Onboard Audio",
            ),
            # without a description it is the name
            card(31, "usb", "off", profile("off")),
        ]
        self.sources = [
            source(3, "speaker.monitor", monitor_of_sink=1),
            source(4, "mic"),
            source(5, "old", None),
            source(6, "gone.monitor", monitor_of_sink=9),
        ]
        self.sink_inputs = [
            sink_input(
                10,
                {"application.name": "Brave", "application.process.binary": "brave", "application.process.id": "42"},
                values=(0.6, 0.3),
            ),
            sink_input(11, {"application.process.binary": "mpv"}, corked=1, sink=1),
            sink_input(12, {}, name="stream name"),
            sink_input(13, {}),
            sink_input(14, {"node.name": "Telegram"}, name="Playback Stream"),
        ]
        self.source_outputs = [
            source_output(20, 4, {"application.name": "WEBRTC VoiceEngine", "application.process.binary": "Discord"}),
            source_output(21, 3, {"application.process.binary": "obs"}, corked=1),
            # what a capture of something else than a device records is not known
            source_output(22, PA_INVALID_INDEX, {}, name="per stream"),
            # the monitor of an output that is gone
            source_output(23, 6, {"application.name": "recorder"}),
            # level meters (pavucontrol's, the daemon's and the mixer's own) don't count
            source_output(24, 4, {"media.name": "Peak detect", "stream.monitor": "true"}),
            source_output(25, 4, {"application.name": "xtouch-daemon", "node.passive": "true"}),
            source_output(
                26, 4, {"application.name": "xtouch-mixer", "media.name": "X-Touch meter", "node.passive": "true"}
            ),
        ]
        self.events: asyncio.Queue[object] = asyncio.Queue()
        self.calls: list[tuple[str, Any, Any]] = []
        self.fail: BaseException | None = None
        self.snapshots = 0
        self.replaces_sinks = False
        self.clients: list[Any] = []

    async def __aenter__(self) -> FakePulse:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def server_info(self) -> Any:
        self.snapshots += 1
        return self.server

    async def sink_list(self) -> list[Any]:
        return self.sinks

    async def source_list(self) -> list[Any]:
        return self.sources

    async def sink_input_list(self) -> list[Any]:
        return self.sink_inputs

    async def source_output_list(self) -> list[Any]:
        return self.source_outputs

    async def card_list(self) -> list[Any]:
        return self.cards

    async def get_card_by_name(self, name: str) -> Any:
        return self._find(self.cards, name)

    async def card_profile_set(self, card: Any, profile: str) -> None:
        if profile not in [p.name for p in card.profile_list]:
            raise pulsectl.PulseIndexError(profile)
        self.calls.append(("profile", card.name, profile))
        card.profile_active = next(p for p in card.profile_list if p.name == profile)
        if self.replaces_sinks:
            # the sinks of the old profile go a while after the switch, the new one comes later
            loop = asyncio.get_running_loop()
            loop.call_later(0.2, lambda: setattr(self, "sinks", [s for s in self.sinks if s.card != card.index]))
            loop.call_later(0.5, lambda: self.sinks.append(sink(50, "digital_out", card=card.index)))

    async def module_load(self, name: str, args: str = "") -> int:
        self.calls.append(("load", name, args))
        hold = sink(99, "xtouch_hold")
        hold.owner_module = 7
        # the properties of `sink_properties="..."`
        properties = args.partition('sink_properties="')[2].rstrip('"')
        hold.proplist = dict(pair.split("=", 1) for pair in properties.split())
        self.sinks.append(hold)
        return 7

    async def client_list(self) -> list[Any]:
        return self.clients

    async def module_unload(self, index: int) -> None:
        self.calls.append(("unload", index, None))
        self.sinks = [s for s in self.sinks if s.name != "xtouch_hold"]

    async def subscribe_events(self, *facilities: str) -> AsyncIterator[object]:
        while True:
            event = await self.events.get()
            if isinstance(event, BaseException):
                raise event
            if event is None:
                return
            yield event

    def _find(self, items: list[Any], name: str) -> Any:
        if self.fail is not None:
            raise self.fail
        for item in items:
            if item.name == name:
                return item
        raise pulsectl.PulseIndexError(name)

    async def get_sink_by_name(self, name: str) -> Any:
        return self._find(self.sinks, name)

    async def get_source_by_name(self, name: str) -> Any:
        return self._find(self.sources, name)

    async def sink_input_info(self, index: int) -> Any:
        if self.fail is not None:
            raise self.fail
        for item in self.sink_inputs:
            if item.index == index:
                return item
        raise pulsectl.PulseIndexError(index)

    async def volume_set(self, obj: Any, value: Any) -> None:
        self.calls.append(("volume", obj.name or obj.index, list(value.values)))

    async def mute(self, obj: Any, muted: bool) -> None:
        self.calls.append(("mute", obj.name or obj.index, muted))

    async def sink_input_move(self, index: int, sink: int) -> None:
        self.calls.append(("move", index, sink))
        for item in self.sink_inputs:
            if item.index == index:
                item.sink = sink

    async def port_set(self, obj: Any, port: str) -> None:
        self.calls.append(("port", obj.name, port))

    async def source_output_info(self, index: int) -> Any:
        return next(item for item in self.source_outputs if item.index == index)

    async def source_output_volume_set(self, index: int, value: Any) -> None:
        self.calls.append(("capture volume", index, list(value.values)))

    async def source_output_mute(self, index: int, muted: bool) -> None:
        self.calls.append(("capture mute", index, muted))

    async def source_output_move(self, index: int, source: int) -> None:
        self.calls.append(("capture move", index, source))

    async def default_set(self, obj: Any) -> None:
        if obj.name == "broken":
            raise pulsectl.PulseOperationFailed(obj.index)
        self.server.default_sink_name = obj.name
        self.calls.append(("default", obj.name, None))
