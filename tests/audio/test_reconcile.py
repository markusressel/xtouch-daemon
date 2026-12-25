"""
The reconciler: what `plan()` repairs, one row per kind of drift, how `Repairs` keeps it from fighting another
program, and the `Reconciler` that carries it out after a snapshot and again when a repair that waited is due.
"""

import asyncio
import logging
from dataclasses import replace

import pytest

from tests.support.audio import FakeBackend, output
from xtouch_daemon.audio import reconcile
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Boost, Direction, NodeKind, OwnNode
from xtouch_daemon.audio.reconcile import (
    Action,
    BoostDefault,
    EndFilter,
    Evacuate,
    HoldFull,
    Reconciler,
    Repairs,
    ToBoost,
    UnloadHold,
    Unmute,
    Wanted,
    plan,
)

SPEAKER = "speaker"
OUT = (Direction.OUTPUT, SPEAKER)
BOOST = Boost(Direction.OUTPUT, SPEAKER, "xtouch_boost_speaker", 100, False, False)
OURS = Wanted(ours=frozenset({100}), boosts=frozenset({OUT}))
BROWSER = "xtouch_loudness_browser"


def node(pid: int | None, index: int = 7, streams: tuple[int, ...] = ()) -> OwnNode:
    return OwnNode(NodeKind.LOUDNESS, BROWSER, pid, index=index, streams=streams)


def boost_node(pid: int, streams: tuple[int, ...] = ()) -> OwnNode:
    return OwnNode(NodeKind.BOOST, "xtouch_boost_speaker", pid, index=9, streams=streams, device=SPEAKER)


def hold(pid: int | None, module: int | None = 7) -> OwnNode:
    return OwnNode(NodeKind.HOLD, "xtouch_hold", pid, module=module)


@pytest.mark.parametrize(
    ("state", "wanted", "actions"),
    [
        pytest.param(AudioState(nodes=(node(100),)), OURS, [], id="our filter"),
        # a daemon before crashed outside systemd, or a second one of the same name: its streams go to ours, by index
        pytest.param(
            AudioState(nodes=(node(100), node(200, index=8, streams=(30,)))),
            OURS,
            [Evacuate(Direction.OUTPUT, 30, BROWSER, node=7), EndFilter(BROWSER, 200, occupied=True)],
            id="an orphan with streams and our node",
        ),
        pytest.param(
            AudioState(nodes=(boost_node(200, streams=(30,)),)),
            OURS,
            [
                Evacuate(Direction.OUTPUT, 30, "xtouch_boost_speaker", target=SPEAKER, raw=True),
                EndFilter("xtouch_boost_speaker", 200, occupied=True),
            ],
            id="an orphan boost without ours: to the device itself",
        ),
        pytest.param(AudioState(nodes=(node(200),)), OURS, [EndFilter(BROWSER, 200)], id="an empty orphan"),
        # another daemon's or another program's
        pytest.param(AudioState(nodes=(node(201, streams=(30,)),)), OURS, [], id="a stranger"),
        pytest.param(AudioState(nodes=(node(None),)), OURS, [], id="no process told"),
        pytest.param(AudioState(nodes=(hold(300),)), OURS, [UnloadHold(7, 300)], id="hold of an ended process"),
        pytest.param(AudioState(nodes=(hold(301),)), OURS, [], id="hold of a process that switches"),
        pytest.param(
            AudioState(boosts=(replace(BOOST, volume=40, muted=True, default=True, streams=(5, 6)),)),
            OURS,
            [HoldFull(*OUT), Unmute(*OUT), BoostDefault(*OUT), ToBoost(*OUT, 5), ToBoost(*OUT, 6)],
            id="a boosted device drifted",
        ),
        *(
            pytest.param(
                AudioState(outputs=(replace(output(SPEAKER, 50), muted=True),), boosts=(replace(BOOST, **there),)),
                OURS,
                actions,
                id=f"a muted boost: its device stays muted while something plays to it ({', '.join(there)})",
            )
            for there, actions in (
                ({"muted": True, "default": True}, [BoostDefault(*OUT)]),
                ({"muted": True, "streams": (5,)}, [ToBoost(*OUT, 5)]),
                ({"muted": True, "filters": (5,)}, []),
                ({"muted": True}, [Unmute(*OUT)]),
            )
        ),
        pytest.param(
            AudioState(boosts=(replace(BOOST, streams=(5, 6)),)),
            replace(OURS, filtered=frozenset({5})),
            [ToBoost(*OUT, 6)],
            id="a stream a channel moves into its loudness filter stays the channel's",
        ),
        pytest.param(AudioState(boosts=(BOOST,)), OURS, [], id="a boosted device as it should be"),
        # its handover or its end runs: the device's volume is the boost's to set
        pytest.param(
            AudioState(boosts=(replace(BOOST, volume=40),)), Wanted(frozenset({100})), [], id="a boost not settled"
        ),
        pytest.param(replace(DISCONNECTED, nodes=(hold(300),)), OURS, [], id="no sound server"),
    ],
)
def test_the_plan(state: AudioState, wanted: Wanted, actions: list[Action]) -> None:
    assert plan(state, wanted, ended={300}, orphans={200}) == actions


def test_a_repair_that_comes_back_shortly_after_waits_longer_each_time() -> None:
    repairs = Repairs()
    action = HoldFull(*OUT)
    # at once, then 1, 2 s after the repair before
    assert repairs.due([action], 0.0) == ([(action, 1)], None)
    assert repairs.due([action], 0.5) == ([], 1.0)
    assert repairs.due([action], 1.0) == ([(action, 2)], None)
    assert repairs.due([], 1.1) == ([], None)
    assert repairs.due([action], 2.0) == ([], 3.0)
    assert repairs.due([action], 3.0) == ([(action, 3)], None)
    # gone for QUIET: new again (e.g. each time your headphones connect)
    assert repairs.due([], 4.0) == ([], None)
    assert repairs.due([action], 4.0 + reconcile.QUIET) == ([(action, 1)], None)


def test_an_orphan_is_ended_only_when_it_stays_and_its_streams_left() -> None:
    repairs = Repairs()
    occupied, empty = EndFilter(BROWSER, 200, occupied=True), EndFilter(BROWSER, 200)
    assert repairs.due([empty], 0.0) == ([], reconcile.FOREIGN_GRACE)
    # it went (the filter ended by itself), and came again: the grace starts again
    assert repairs.due([], 1.0) == ([], None)
    assert repairs.due([occupied], 2.0) == ([], 2.0 + reconcile.FOREIGN_GRACE + reconcile.EVACUATE_TIMEOUT)
    # its streams moved: no more waiting for them
    assert repairs.due([empty], 2.0 + reconcile.FOREIGN_GRACE) == ([(empty, 1)], None)


async def test_the_reconciler_repairs_after_a_snapshot_and_backs_off_from_another_program(
    caplog: pytest.LogCaptureFixture,
) -> None:
    backend = FakeBackend()
    killed: list[int] = []
    owned = {200}
    reconciler = Reconciler(
        backend, lambda state: OURS, owned.__contains__, alive=lambda pid: False, kill=killed.append
    )
    drifted = AudioState(boosts=(replace(BOOST, volume=40),), nodes=(node(200), node(201), hold(300)))
    with caplog.at_level(logging.INFO, logger=reconcile.__name__):
        reconciler.update(drifted)
        await asyncio.sleep(0.1)
        assert backend.calls == [
            ("unload_module", 7),
            ("set_device_volume", Direction.OUTPUT, SPEAKER, 100, "raw"),
        ]
        # another program sets it again and again: back at once, then after 1 s, 2 s ...
        backend.calls.clear()
        for _ in range(3):
            reconciler.update(replace(drifted, nodes=(node(200), node(201))))
            await asyncio.sleep(0.1)
        assert backend.calls == []
        await asyncio.sleep(1)
        assert backend.calls == [("set_device_volume", Direction.OUTPUT, SPEAKER, 100, "raw")]
        # the orphan after its grace, checked once more; never the stranger
        owned.clear()
        await asyncio.sleep(2)
        assert len(backend.calls) == 2
        assert killed == []
    messages = [record.getMessage() for record in caplog.records]
    # the stranger once; the orphan when it was no filter of this daemon's any more at its end
    assert [message for message in messages if "alone" in message] == [
        "Leaving the filter of process 201 alone: it is no filter of this daemon's",
        "Leaving the filter of process 200 alone: it is no filter of this daemon's",
    ]
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert warnings == [
        "boost of speaker: the device itself back to 100%, its boost has the volume: something else keeps changing "
        "it, it is set back at most every 4 s"
    ]
    await reconciler.close()
    reconciler.update(drifted)
    await asyncio.sleep(10)
    assert len(backend.calls) == 2


async def test_the_reconciler_ends_an_orphan_after_its_grace() -> None:
    killed: list[int] = []
    reconciler = Reconciler(FakeBackend(), lambda state: OURS, lambda pid: pid == 200, kill=killed.append)
    reconciler.update(AudioState(nodes=(node(100), node(200, index=8))))
    await asyncio.sleep(reconcile.FOREIGN_GRACE - 0.1)
    assert killed == []
    await asyncio.sleep(0.2)
    assert killed == [200]
    await reconciler.close()
