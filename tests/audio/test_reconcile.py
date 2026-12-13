"""
The reconciler: what `plan()` repairs, one row per kind of drift, how `Repairs` keeps it from fighting another
program, and the `Reconciler` that carries it out after a snapshot and again when a repair that waited is due.
"""

import asyncio
import logging
from dataclasses import replace

import pytest

from tests.support.audio import FakeBackend
from xtouch_daemon.audio import reconcile
from xtouch_daemon.audio.model import DISCONNECTED, AudioState, Boost, Direction, NodeKind, OwnNode
from xtouch_daemon.audio.reconcile import (
    Action,
    BoostDefault,
    EndFilter,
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


def node(pid: int | None, kind: NodeKind = NodeKind.LOUDNESS, program: str | None = "pipewire") -> OwnNode:
    return OwnNode(kind, "xtouch_loudness_browser", pid, program=program)


def hold(pid: int | None, module: int | None = 7) -> OwnNode:
    return OwnNode(NodeKind.HOLD, "xtouch_hold", pid, module=module)


@pytest.mark.parametrize(
    ("state", "wanted", "actions"),
    [
        pytest.param(AudioState(nodes=(node(100),)), OURS, [], id="our filter"),
        # a daemon before crashed outside systemd, or a second one of the same name
        pytest.param(
            AudioState(nodes=(node(100), node(200, NodeKind.BOOST))),
            OURS,
            [EndFilter("xtouch_loudness_browser", 200)],
            id="a filter not of ours",
        ),
        pytest.param(AudioState(nodes=(node(200, program="python"),)), OURS, [], id="not a pipewire"),
        pytest.param(AudioState(nodes=(node(None),)), OURS, [], id="no process told"),
        pytest.param(AudioState(nodes=(hold(300),)), OURS, [UnloadHold(7, 300)], id="hold of an ended process"),
        pytest.param(AudioState(nodes=(hold(301),)), OURS, [], id="hold of a process that switches"),
        pytest.param(AudioState(nodes=(hold(None),)), OURS, [], id="hold without a process"),
        pytest.param(
            AudioState(boosts=(replace(BOOST, volume=40, muted=True, default=True, streams=(5, 6)),)),
            OURS,
            [
                HoldFull(*OUT),
                Unmute(*OUT),
                BoostDefault(*OUT),
                ToBoost(*OUT, 5),
                ToBoost(*OUT, 6),
            ],
            id="a boosted device drifted",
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
    assert plan(state, wanted, ended={300}) == actions


def test_a_repair_that_comes_back_waits_longer_each_time_and_starts_over_when_calm() -> None:
    repairs = Repairs()
    action = HoldFull(*OUT)
    # at once, then 1, 2, 4 s after the repair before
    assert repairs.due([action], 0.0) == ([(action, 1)], None)
    assert repairs.due([action], 0.5) == ([], 1.0)
    assert repairs.due([action], 1.0) == ([(action, 2)], None)
    assert repairs.due([], 1.1) == ([], None)
    assert repairs.due([action], 2.0) == ([], 3.0)
    assert repairs.due([action], 3.0) == ([(action, 3)], None)
    # gone for CALM after its last repair: new again
    assert repairs.due([], 4.0) == ([], None)
    assert repairs.due([action], 3.0 + reconcile.CALM) == ([(action, 1)], None)


def test_a_filter_not_of_ours_is_ended_only_when_it_stays() -> None:
    repairs = Repairs()
    action = EndFilter("xtouch_loudness_browser", 200)
    assert repairs.due([action], 0.0) == ([], reconcile.FOREIGN_GRACE)
    # it went (the filter ended by itself), and came again: the grace starts again
    assert repairs.due([], 1.0) == ([], None)
    assert repairs.due([action], 2.0) == ([], 2.0 + reconcile.FOREIGN_GRACE)
    assert repairs.due([action], 2.0 + reconcile.FOREIGN_GRACE) == ([(action, 1)], None)


async def test_the_reconciler_repairs_after_a_snapshot_and_backs_off_from_another_program(
    caplog: pytest.LogCaptureFixture,
) -> None:
    backend = FakeBackend()
    killed: list[int] = []
    reconciler = Reconciler(backend, lambda: OURS, alive=lambda pid: False, kill=killed.append)
    drifted = AudioState(boosts=(replace(BOOST, volume=40),), nodes=(node(200), hold(300)))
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
            reconciler.update(replace(drifted, nodes=(node(200),)))
            await asyncio.sleep(0.1)
        assert backend.calls == []
        await asyncio.sleep(1)
        assert backend.calls == [("set_device_volume", Direction.OUTPUT, SPEAKER, 100, "raw")]
        await asyncio.sleep(2)
        assert len(backend.calls) == 2
        # the foreign filter, after its grace
        assert killed == [200]
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert warnings == [
        "boost of speaker: the device itself back to 100%, its boost has the volume: something else keeps changing "
        "it, it is set back at most every 4 s"
    ]
    await reconciler.close()
    reconciler.update(drifted)
    await asyncio.sleep(10)
    assert len(backend.calls) == 2
