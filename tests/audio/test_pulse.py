import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pulsectl
import pytest

from tests.audio.test_restore import FakeDump
from tests.support.pulse import RUNNING, FakePulse, sink, sink_input, source, source_output, volume
from xtouch_daemon.audio import pulse as pulse_module
from xtouch_daemon.audio.backend import AudioCommandError
from xtouch_daemon.audio.model import (
    DISCONNECTED,
    AudioFormat,
    AudioState,
    Boost,
    Card,
    Direction,
    NodeKind,
    OwnNode,
    Profile,
)
from xtouch_daemon.audio.pulse import (
    PROFILE_TIMEOUT,
    PULSE_TIMEOUT,
    SETTLE_DELAY,
    PulseBackend,
    scaled_volume,
)
from xtouch_daemon.audio.restore import FALLBACK, Restores
from xtouch_daemon.config.values import HideStreams


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pulse_module, "RECONNECT_DELAY", 0.01)
    monkeypatch.setattr(pulse_module, "SETTLE_DELAY", 0.0)


async def test_a_snapshot_maps_devices_streams_and_defaults():
    state = await PulseBackend.snapshot(FakePulse())

    assert [(d.name, d.description, d.volume, d.muted, d.running) for d in state.outputs] == [
        ("speaker", "Speaker", 50, False, True),
        # without a description it is the name, the loudest channel is the volume
        ("buds", "buds", 80, True, False),
    ]
    # the monitor of an output is not an input
    assert [d.name for d in state.inputs] == ["mic", "old"]
    assert all(d.direction == Direction.INPUT for d in state.inputs)
    assert [(s.balance, s.pid) for s in state.streams][:2] == [(-0.5, 42), (0.0, None)]
    assert state.outputs[0].balance == 0.0
    # the volume not rounded, for the gain of the meters; a muted device has none
    assert [(d.fraction, d.gain) for d in state.outputs] == [(0.5, 0.125), (0.8, 0.0)]
    assert state.streams[0].fraction == 0.6
    assert [(s.index, s.app, s.binary, s.volume, s.corked) for s in state.streams] == [
        (10, "Brave", "brave", 60, False),
        (11, "mpv", "mpv", 60, True),
        (12, "stream name", "", 60, False),
        (13, "#13", "", 60, False),
        (14, "Telegram", "", 60, False),
    ]
    assert [(c.index, c.app, c.binary, c.device, c.direction, c.corked) for c in state.captures] == [
        (20, "WEBRTC VoiceEngine", "Discord", "mic", Direction.INPUT, False),
        (21, "obs", "obs", "speaker", Direction.OUTPUT, True),
        (22, "per stream", "", None, None, False),
        (23, "recorder", "", None, None, False),
    ]
    assert state.default_output == "speaker"
    assert state.default_input == "mic"
    assert state.connected
    assert [d.card for d in state.outputs] == ["onboard", None]
    assert state.cards == (
        Card(
            "onboard",
            "analog",
            (Profile("analog", "Analog Output"), Profile("digital", "Digital Output")),
            "Onboard Audio",
        ),
        Card("usb", "off", (Profile("off", "off"),)),
    )


def test_a_volume_keeps_the_balance_between_the_channels():
    assert scaled_volume([0.8, 0.4], 50) == pytest.approx([0.5, 0.25])
    assert scaled_volume([0.0, 0.0], 30) == pytest.approx([0.3, 0.3])
    assert scaled_volume([1.0], -5) == [0.0]
    assert scaled_volume([], 40) == []


async def wait_for(condition: Callable[[], bool]) -> None:
    for _ in range(1000):
        if condition():
            return
        await asyncio.sleep(0.001)
    raise AssertionError("the condition did not come true")


async def test_follows_the_sound_server_and_takes_a_snapshot_after_events():
    fake = FakePulse()
    backend = PulseBackend(lambda name: fake)
    states: list[AudioState] = []
    task = asyncio.create_task(backend.run(states.append))
    await wait_for(lambda: len(states) == 1)

    fake.sink_inputs = []
    # a burst of events
    fake.events.put_nowait("sink_input remove")
    fake.events.put_nowait("server change")
    await wait_for(lambda: len(states) >= 2)
    assert states[-1].streams == ()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_new_stream_at_0_waits_for_its_volume_from_wireplumber():
    # pipewire-pulse shows a new stream with its channels at 0 until WirePlumber restored its volume; here PipeWire
    # can't tell (no pw-dump): the fallback
    fake = FakePulse()
    fake.sink_inputs = [sink_input(30, {"application.name": "Game", "object.id": "50"}, values=(0.0, 0.0))]
    backend = PulseBackend(lambda name: fake, restores=Restores(FakeDump(missing=True)))
    states: list[AudioState] = []
    task = asyncio.create_task(backend.run(states.append))
    await wait_for(lambda: len(states) == 1)
    assert [s.ready for s in states[-1].streams] == [False]

    # restored: ready at once
    fake.sink_inputs = [sink_input(30, {"application.name": "Game"}, values=(1.0, 1.0))]
    fake.events.put_nowait("sink_input change")
    await wait_for(lambda: states[-1].streams[0].volume == 100)
    assert states[-1].streams[0].ready

    # a second one that stays at 0 (saved at 0): ready after the fallback, without an event
    fake.sink_inputs = [*fake.sink_inputs, sink_input(31, {"application.name": "Quiet"}, values=(0.0, 0.0))]
    fake.events.put_nowait("sink_input new")
    await wait_for(lambda: len(states[-1].streams) == 2)
    assert [s.ready for s in states[-1].streams] == [True, False]
    count = len(states)
    await asyncio.sleep(FALLBACK - SETTLE_DELAY * 2)
    assert len(states) == count
    await asyncio.sleep(SETTLE_DELAY * 4)
    assert len(states) == count + 1
    assert [s.ready for s in states[-1].streams] == [True, True]

    # a stream turned down to 0 later is not new: it stays ready
    fake.sink_inputs = [sink_input(30, {"application.name": "Game"}, values=(0.0, 0.0)), fake.sink_inputs[1]]
    fake.events.put_nowait("sink_input change")
    await wait_for(lambda: states[-1].streams[0].volume == 0)
    assert states[-1].streams[0].ready
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_lost_connection_is_reported_and_made_again():
    connections: list[FakePulse] = []

    def factory(name: str) -> FakePulse:
        assert name == "xtouch-daemon"
        if len(connections) == 1:
            connections.append(FakePulse())
            # the sound server is not there yet on the second try
            raise pulsectl.PulseError("connection refused")
        connections.append(FakePulse())
        return connections[-1]

    backend = PulseBackend(factory)
    states: list[AudioState] = []
    task = asyncio.create_task(backend.run(states.append))
    await wait_for(lambda: len(states) == 1)
    assert states[0].connected

    # the connection is lost: pulsectl raises PulseDisconnected, which is not a PulseError
    connections[0].events.put_nowait(pulsectl.PulseDisconnected())
    await wait_for(lambda: len(states) >= 4)
    assert states[1] is DISCONNECTED
    assert states[2] is DISCONNECTED
    assert states[3].connected
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def connected_backend() -> tuple[PulseBackend, FakePulse, asyncio.Task[None]]:
    fake = FakePulse()
    backend = PulseBackend(lambda name: fake)
    states: list[AudioState] = []
    task = asyncio.create_task(backend.run(states.append))
    await wait_for(lambda: len(states) == 1)
    return backend, fake, task


async def test_carries_out_the_commands_of_the_strips():
    backend, fake, task = await connected_backend()

    await backend.set_device_volume(Direction.OUTPUT, "buds", 40)
    await backend.set_device_mute(Direction.INPUT, "mic", True)
    await backend.set_default(Direction.OUTPUT, "buds")
    await backend.set_default(Direction.INPUT, "mic")
    await backend.set_stream_volume(10, 30)
    await backend.set_stream_mute(10, False)
    await backend.set_card_profile("onboard", "digital")
    await backend.set_device_balance(Direction.OUTPUT, "speaker", 0.5)
    await backend.set_stream_balance(10, -1.0)

    assert fake.calls[6] == ("profile", "onboard", "digital")
    assert fake.calls[7][:2] == ("volume", "speaker")
    assert fake.calls[7][2] == pytest.approx([0.25, 0.5])
    assert fake.calls[8][:2] == ("volume", 10)
    assert fake.calls[8][2] == pytest.approx([0.6, 0.0])
    assert fake.calls[0][:2] == ("volume", "buds")
    assert fake.calls[0][2] == pytest.approx([0.4, 0.2])
    assert fake.calls[1:4] == [("mute", "mic", True), ("default", "buds", None), ("default", "mic", None)]
    assert fake.calls[4][:2] == ("volume", 10)
    assert fake.calls[4][2] == pytest.approx([0.3, 0.15])
    assert fake.calls[5] == ("mute", 10, False)
    task.cancel()


async def test_a_profile_switch_mutes_the_new_output_before_it_is_the_default():
    backend, fake, task = await connected_backend()
    fake.replaces_sinks = True

    await backend.set_card_profile("onboard", "digital", muted=True)

    calls = [call for call in fake.calls if call[0] in ("mute", "default")]
    assert calls == [("default", "xtouch_hold", None), ("mute", "digital_out", True), ("default", "digital_out", None)]
    task.cancel()


async def test_a_profile_switch_holds_the_default_on_a_null_sink_so_browsers_do_not_pause():
    backend, fake, task = await connected_backend()
    fake.replaces_sinks = True

    await backend.set_card_profile("onboard", "digital")

    # the default is on the card: the hold sink is the default and has its streams before the switch; a real sink
    # gets both before the hold sink goes, a while after
    assert fake.calls == [
        ("load", "module-null-sink", fake.calls[0][2]),
        ("default", "xtouch_hold", None),
        ("move", 11, 99),
        ("profile", "onboard", "digital"),
        ("default", "digital_out", None),
        ("move", 11, 50),
        ("unload", 7, None),
    ]
    assert fake.server.default_sink_name == "digital_out"
    state = await PulseBackend.snapshot(fake)
    assert [o.name for o in state.outputs] == ["buds", "digital_out"]
    task.cancel()


async def test_switches_asked_for_quickly_skip_the_ones_that_are_obsolete():
    backend, fake, task = await connected_backend()
    fake.replaces_sinks = True

    # pressed three times while the first switch still runs: the second is obsolete, the third the card is in
    await asyncio.gather(
        backend.set_card_profile("onboard", "digital"),
        backend.set_card_profile("onboard", "analog"),
        backend.set_card_profile("onboard", "digital"),
    )

    assert [call for call in fake.calls if call[0] == "profile"] == [("profile", "onboard", "digital")]
    task.cancel()


async def test_a_profile_switch_without_the_default_on_the_card_has_no_hold_sink():
    backend, fake, task = await connected_backend()
    fake.replaces_sinks = True
    fake.server.default_sink_name = "buds"

    await backend.set_card_profile("onboard", "digital")

    assert fake.calls == [("profile", "onboard", "digital")]
    task.cancel()


def channels(*pairs: tuple[str, float]) -> SimpleNamespace:
    return SimpleNamespace(channel_list=[name for name, _ in pairs], volume=volume(*(value for _, value in pairs)))


def test_volumes_go_above_where_the_sliders_of_pavucontrol_end() -> None:
    # pulsectl stops at 153 %; the strips go up to 200 %
    struct = pulse_module.Volume([2.0, 1.0]).to_struct()
    assert list(struct.values)[: struct.channels] == [2 * 65536, 65536]
    struct = pulse_module.Volume([1e9]).to_struct()
    assert struct.values[0] == pulsectl._pulsectl.PA_VOLUME_MAX


async def test_the_loudness_filters_are_neither_outputs_nor_streams_of_applications():
    pulse = FakePulse()
    filter_sink = sink(7, "xtouch_loudness_browser", "Browser")
    filter_sink.proplist = {"xtouch.loudness": "browser"}
    pulse.sinks = [*pulse.sinks, filter_sink]
    brave = sink_input(30, {"application.name": "Brave"})
    brave.sink = 7
    out = sink_input(31, {"xtouch.loudness": "browser"})
    out.sink = pulse.sinks[0].index
    pulse.sink_inputs = [brave, out]

    state = await PulseBackend.snapshot(pulse)

    assert "xtouch_loudness_browser" not in [device.name for device in state.outputs]
    assert [(s.index, s.sink) for s in state.streams] == [(30, "xtouch_loudness_browser")]
    assert state.filter_of("browser") == state.filters[0]
    assert state.filters[0].sink == pulse.sinks[0].name


async def test_a_stream_without_channels_yet_has_no_known_volume():
    pulse = FakePulse()
    pulse.sink_inputs = [sink_input(30, {"application.name": "Game"}, values=()), sink_input(31, {})]

    state = await PulseBackend.snapshot(pulse)

    assert [(s.index, s.volume, s.ready) for s in state.streams] == [(30, 0, False), (31, 60, True)]


async def test_a_snapshot_lists_the_nodes_of_the_filters_and_hold_sinks_with_their_processes():
    pulse = FakePulse()
    ours = sink(7, "xtouch_loudness_browser")
    ours.proplist = {"xtouch.loudness": "browser", "client.id": "45"}
    # of a daemon before, the same name; its client's index (object.serial) is another number than its id
    left = sink(8, "xtouch_loudness_browser")
    left.proplist = {"xtouch.loudness": "browser", "client.id": "46"}
    # no client told: never paired with a client without an id
    unknown = sink(10, "xtouch_loudness_game")
    unknown.proplist = {"xtouch.loudness": "game"}
    hold = sink(99, "xtouch_hold")
    hold.owner_module = 12
    hold.proplist = {"xtouch.hold.pid": "300"}
    pulse.sinks = [*pulse.sinks, ours, left, unknown, hold]
    boost = source(9, "xtouch_boost_mic")
    boost.proplist = {"xtouch.boost": "mic", "client.id": "47"}
    pulse.sources = [*pulse.sources, boost]
    pulse.sink_inputs = [sink_input(30, {}, sink=8), sink_input(31, {}, sink=7)]
    pulse.source_outputs = [source_output(40, 9, {})]
    pulse.clients = [
        SimpleNamespace(index=70, proplist={"object.id": "45", "pipewire.sec.pid": "100"}),
        # what a client tells itself is no proof
        SimpleNamespace(index=71, proplist={"object.id": "46", "application.process.id": "200"}),
        SimpleNamespace(index=72, proplist={"pipewire.sec.pid": "1"}),
    ]

    state = await PulseBackend.snapshot(pulse)

    loudness, boosted, hold_kind = NodeKind.LOUDNESS, NodeKind.BOOST, NodeKind.HOLD
    assert state.nodes == (
        OwnNode(loudness, "xtouch_loudness_browser", 100, index=7, streams=(31,)),
        OwnNode(loudness, "xtouch_loudness_browser", None, index=8, streams=(30,)),
        OwnNode(loudness, "xtouch_loudness_game", None, index=10),
        OwnNode(hold_kind, "xtouch_hold", 300, index=99, module=12),
        OwnNode(boosted, "xtouch_boost_mic", None, index=9, direction=Direction.INPUT, streams=(40,), device="mic"),
    )


async def test_the_mixer_reads_ports_media_and_the_volume_of_recordings_and_changes_them():
    fake = FakePulse()
    fake.sinks[0].port_list = [
        SimpleNamespace(name="headphones", description="Headphones", available="yes"),
        SimpleNamespace(name="lineout", description="Line Out", available="no"),
    ]
    fake.sinks[0].port_active = fake.sinks[0].port_list[0]
    fake.sink_inputs[0].proplist["media.name"] = "YouTube"
    fake.sink_inputs[0].proplist["media.role"] = "Notification"
    fake.source_outputs[0].volume = volume(0.5, 0.25)
    fake.source_outputs[0].mute = 1
    # the format (the copy of libpulse's sample spec) and the ids of PipeWire
    fake.sinks[0].sample_spec = SimpleNamespace(format=5, rate=48000, channels=2)
    fake.sinks[0].proplist = {"object.serial": "41", "object.id": "12"}
    fake.sink_inputs[0].proplist["object.id"] = "77"
    state = await PulseBackend.snapshot(fake)

    speaker = state.outputs[0]
    assert speaker.port == "headphones"
    assert [(port.name, port.available) for port in speaker.ports] == [("headphones", True), ("lineout", False)]
    assert state.streams[0].media == "YouTube"
    assert state.streams[0].event
    assert (state.captures[0].volume, state.captures[0].muted) == (50, True)
    assert (speaker.format, speaker.serial, speaker.node) == (AudioFormat(2, 48000, "F32LE"), 41, 12)
    assert (speaker.channels, speaker.positions) == ((0.5, 0.5), ("front-left", "front-right"))
    assert state.streams[0].node == 77

    backend = PulseBackend(lambda name: fake)
    task = asyncio.create_task(backend.run(lambda state: None))
    await wait_for(lambda: backend._pulse is not None)  # pyright: ignore[reportPrivateUsage]
    await backend.set_device_port(Direction.OUTPUT, "speaker", "lineout")
    await backend.set_capture_volume(20, 100)
    await backend.set_capture_mute(20, False)
    await backend.move_capture(20, "mic")
    await backend.set_device_channels(Direction.OUTPUT, "speaker", (0.8, 0.4))
    assert fake.calls == [
        ("port", "speaker", "lineout"),
        ("capture volume", 20, [1.0, 0.5]),
        ("capture mute", 20, False),
        ("capture move", 20, 4),
        ("volume", "speaker", [0.8, 0.4]),
    ]
    task.cancel()


def filter_streams() -> FakePulse:
    """An application, the output of a filter chain and of a loopback, and the output of a loudness filter."""
    pulse = FakePulse()
    pulse.sink_inputs = [
        sink_input(40, {"application.name": "Brave"}),
        sink_input(41, {"node.name": "speaker_boost.output", "node.link-group": "filter-chain-1-8"}),
        sink_input(42, {"node.name": "echo.output", "node.link-group": "loopback-1-2"}),
        sink_input(43, {"xtouch.loudness": "browser", "node.link-group": "filter-chain-2-8"}),
    ]
    return pulse


@pytest.mark.parametrize(
    ("hide", "applications"),
    [("filters", [40, 42]), ("virtual", [40]), ("none", [40, 41, 42])],
)
async def test_the_streams_of_filter_chains_and_virtual_devices_are_no_applications(
    hide: HideStreams, applications: list[int]
):
    state = await PulseBackend.snapshot(filter_streams(), hide)

    assert [stream.index for stream in state.streams] == applications
    # the daemon's own loudness filter stays apart, whatever the setting
    assert [stream.index for stream in state.filters] == [43]


async def test_the_capture_half_of_a_filter_chain_records_for_no_application():
    pulse = FakePulse()
    pulse.source_outputs = [
        source_output(20, 4, {"application.name": "Discord"}),
        source_output(21, 4, {"node.name": "mic_limited.capture", "node.link-group": "filter-chain-1-8"}),
    ]

    assert [c.index for c in (await PulseBackend.snapshot(pulse)).captures] == [20]
    assert [c.index for c in (await PulseBackend.snapshot(pulse, "none")).captures] == [20, 21]


async def test_another_hide_streams_takes_a_new_snapshot_at_once():
    fake = filter_streams()
    backend = PulseBackend(lambda name: fake)
    states: list[AudioState] = []
    task = asyncio.create_task(backend.run(states.append))
    await wait_for(lambda: len(states) == 1)
    assert [stream.index for stream in states[-1].streams] == [40, 42]

    # no event of the sound server: the change of the configuration alone
    backend.set_hide_streams("virtual")
    await wait_for(lambda: len(states) == 2)
    assert [stream.index for stream in states[-1].streams] == [40]
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


def boosted_pulse(direction: Direction) -> FakePulse:
    """
    The speaker (or the microphone) with its boost: its own node at 100 %, the boost's at 40 %, an application on the
    boost, the boost's own stream on the device, and the boost the default.
    """
    pulse = FakePulse()
    marks = {"xtouch.boost": "raw", "object.serial": "77", "object.id": "70"}
    if direction == Direction.OUTPUT:
        raw = sink(40, "raw", "Speaker", values=(1.0, 1.0), card=30)
        node = sink(41, "xtouch_boost_raw", "Speaker", RUNNING, values=(0.4, 0.4))
        node.proplist = {**marks, "xtouch.boost.db": "10.0"}
        pulse.sinks = [*pulse.sinks, raw, node]
        pulse.sink_inputs = [
            sink_input(30, {"application.name": "Brave"}, sink=41),
            sink_input(31, {"xtouch.boost": "raw", "node.link-group": "filter-chain-1-2"}, sink=40),
        ]
        pulse.server.default_sink_name = "xtouch_boost_raw"
    else:
        raw = source(40, "raw")
        raw.volume = volume(1.0, 1.0)
        node = source(41, "xtouch_boost_raw", state=RUNNING)
        node.volume = volume(0.4, 0.4)
        node.proplist = {**marks, "xtouch.boost.db": "10.0"}
        pulse.sources = [*pulse.sources, raw, node]
        pulse.source_outputs = [
            source_output(30, 41, {"application.name": "Discord"}),
            # the boost records the microphone: no application that records, whatever hide_streams says
            source_output(31, 40, {"xtouch.boost": "raw"}),
        ]
        pulse.server.default_source_name = "xtouch_boost_raw"
    return pulse


@pytest.mark.parametrize("direction", [Direction.OUTPUT, Direction.INPUT])
async def test_a_boosted_device_is_one_device_with_the_volume_of_its_boost(direction: Direction) -> None:
    pulse = boosted_pulse(direction)

    state = await PulseBackend.snapshot(pulse, "none")

    device = state.device(direction, "raw")
    assert device is not None
    assert (device.volume, device.boost, device.boost_node, device.serial, device.node) == (
        40,
        10.0,
        "xtouch_boost_raw",
        77,
        70,
    )
    assert device.running
    assert "xtouch_boost_raw" not in [each.name for each in state.devices(direction)]
    assert state.default_name(direction) == "raw"
    if direction == Direction.OUTPUT:
        assert [(s.index, s.sink) for s in state.streams] == [(30, "raw")]
    else:
        assert [(c.index, c.device) for c in state.captures] == [(30, "raw")]
    assert state.boost_of(direction, "raw") == Boost(direction, "raw", "xtouch_boost_raw", 100, False, False, (), (30,))

    # the card in another profile: neither the device nor its boost
    if direction == Direction.OUTPUT:
        pulse.sinks = [each for each in pulse.sinks if each.name != "raw"]
    else:
        pulse.sources = [each for each in pulse.sources if each.name != "raw"]
    state = await PulseBackend.snapshot(pulse)
    assert [each.name for each in state.devices(direction) if "raw" in each.name] == []
    assert state.boosts == ()


@pytest.mark.parametrize("direction", [Direction.OUTPUT, Direction.INPUT])
async def test_the_commands_for_a_boosted_device_go_to_its_boost(direction: Direction) -> None:
    fake = boosted_pulse(direction)
    backend = PulseBackend(lambda name: fake)
    task = asyncio.create_task(backend.run(lambda state: None))
    await wait_for(lambda: backend._boosts != {})  # pyright: ignore[reportPrivateUsage]

    await backend.set_device_mute(direction, "raw", True)
    await backend.set_default(direction, "raw")
    await backend.set_device_mute(direction, "raw", False, raw=True)
    assert fake.calls[:3] == [
        ("mute", "xtouch_boost_raw", True),
        ("default", "xtouch_boost_raw", None),
        ("mute", "raw", False),
    ]
    if direction == Direction.OUTPUT:
        await backend.move_stream(10, "raw")
        await backend.move_stream(10, "raw", raw=True)
        # the ports are the card's
        await backend.set_device_port(direction, "raw", "lineout")
        assert fake.calls[3:] == [("move", 10, 41), ("move", 10, 40), ("port", "raw", "lineout")]
    else:
        await backend.move_capture(20, "raw")
        assert fake.calls[3:] == [("capture move", 20, 41)]
    task.cancel()


async def test_a_profile_switch_to_a_boosted_output_ends_on_its_boost_and_back_on_the_other_output():
    backend, fake, task = await connected_backend()
    # the boost of the digital output waits, lingering, while the card is analog
    boost = sink(41, "xtouch_boost_digital_out", "Speaker")
    boost.proplist = {"xtouch.boost": "digital_out"}
    fake.sinks.append(boost)
    fake.replaces_sinks = True

    await backend.set_card_profile("onboard", "digital")

    # the default and the streams go to the boost, not past it to the output itself
    assert fake.calls[-3:] == [("default", "xtouch_boost_digital_out", None), ("move", 11, 41), ("unload", 7, None)]

    # and back: the boost counts as the card's, so its streams go to the new output instead of staying where nothing
    # plays; the boost's own stream stays with its output
    fake.calls.clear()
    fake.replaces_sinks = False
    fake.sink_inputs = [
        sink_input(11, {"application.process.binary": "mpv"}, sink=41),
        sink_input(12, {"xtouch.boost": "digital_out", "node.dont-fallback": "true"}, sink=50),
    ]
    switch = fake.card_profile_set

    async def switched(card: Any, profile: str) -> None:
        await switch(card, profile)
        loop = asyncio.get_running_loop()
        loop.call_later(0.2, lambda: setattr(fake, "sinks", [s for s in fake.sinks if s.name != "digital_out"]))
        loop.call_later(0.5, lambda: fake.sinks.append(sink(51, "analog_out", card=30)))

    fake.card_profile_set = switched  # type: ignore[method-assign]
    await backend.set_card_profile("onboard", "analog")

    assert [call for call in fake.calls if call[0] in ("move", "default")] == [
        ("default", "xtouch_hold", None),
        ("move", 11, 99),
        ("default", "analog_out", None),
        ("move", 11, 51),
    ]
    task.cancel()


# -- deadlines ------------------------------------------------------------------------------------------------------


async def hang() -> None:
    await asyncio.Event().wait()


async def test_a_call_without_an_answer_counts_as_a_lost_connection():
    fake = FakePulse()
    backend = PulseBackend(lambda name: fake)
    states: list[AudioState] = []
    task = asyncio.create_task(backend.run(states.append))
    await wait_for(lambda: len(states) == 1)
    find = fake.get_sink_by_name
    fake.get_sink_by_name = lambda name: hang()  # type: ignore[method-assign]

    loop = asyncio.get_running_loop()
    start = loop.time()
    with pytest.raises(AudioCommandError, match="PulseTimeout: get_sink_by_name got no answer within 5 s"):
        await backend.set_device_volume(Direction.OUTPUT, "buds", 40)
    assert loop.time() - start == PULSE_TIMEOUT

    # the backend connects again, and the state is fresh
    fake.get_sink_by_name = find  # type: ignore[method-assign]
    fake.sink_inputs = []
    await wait_for(lambda: len(states) == 3)
    assert states[1] is DISCONNECTED
    assert states[2].connected
    assert states[2].streams == ()

    # a snapshot without an answer too
    lists = fake.sink_list
    fake.sink_list = hang  # type: ignore[method-assign]
    fake.events.put_nowait("sink change")
    await asyncio.sleep(PULSE_TIMEOUT)
    await wait_for(lambda: len(states) == 4)
    assert states[3] is DISCONNECTED
    fake.sink_list = lists  # type: ignore[method-assign]
    await wait_for(lambda: len(states) == 5)
    assert states[4].connected
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_switch_without_an_answer_lets_go_and_the_hold_sink_goes():
    backend, fake, task = await connected_backend()
    switch = fake.card_profile_set
    fake.card_profile_set = lambda card, profile: hang()  # type: ignore[method-assign]

    loop = asyncio.get_running_loop()
    start = loop.time()
    with pytest.raises(AudioCommandError, match="no answer within 10 s"):
        await backend.set_card_profile("onboard", "digital")
    # the hold sink and its settling before the switch
    assert round(loop.time() - start, 6) == PROFILE_TIMEOUT + pulse_module.HOLD_SETTLE
    assert not backend._switching.locked()  # pyright: ignore[reportPrivateUsage]

    # the connection that hung can't unload the hold sink: the next one does
    fake.card_profile_set = switch  # type: ignore[method-assign]
    await wait_for(lambda: ("unload", 7, None) in fake.calls)
    assert all(s.name != "xtouch_hold" for s in fake.sinks)
    await wait_for(lambda: backend._pulse is not None)  # pyright: ignore[reportPrivateUsage]
    await backend.set_card_profile("onboard", "digital")
    assert ("profile", "onboard", "digital") in fake.calls
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.parametrize(
    ("pid", "alive", "daemon", "stays"),
    [
        # another process switches with it right now
        ("4242", True, True, True),
        # its process ended
        ("4242", False, False, False),
        # of an older version: only the daemon clears it, never the mixer
        (None, True, False, True),
        (None, True, True, False),
    ],
)
async def test_a_connection_clears_only_a_hold_sink_nobody_switches_with(
    pid: str | None, alive: bool, daemon: bool, stays: bool
):
    fake = FakePulse()
    hold = sink(99, "xtouch_hold")
    hold.owner_module = 7
    hold.proplist = {"xtouch.hold.pid": pid} if pid is not None else {}
    fake.sinks.append(hold)
    backend = PulseBackend(lambda name: fake, clears_unmarked_holds=daemon, alive=lambda pid: alive)
    task = asyncio.create_task(backend.run(lambda state: None))
    await wait_for(lambda: backend._pulse is not None)  # pyright: ignore[reportPrivateUsage]

    assert (("unload", 7, None) not in fake.calls) == stays
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
