"""
The tasks of the daemon: spawned tasks report their failures, supervised components start again with a backoff, a
fatal one ends the daemon, and a boundary keeps a consumer's failure from its producer.
"""

import asyncio
import logging

import pytest

from xtouch_daemon.system import tasks
from xtouch_daemon.system.tasks import Backoff, ComponentFailed, Fatal, Health, Supervisor, Tasks, guarded, spawn


async def test_a_spawned_task_that_fails_is_logged_with_its_traceback_and_counted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    before = tasks.failures[tasks.TASK]

    async def broken() -> None:
        raise KeyError("spawned")

    task = spawn(broken(), "the spawned task")
    await asyncio.gather(task, return_exceptions=True)
    await asyncio.sleep(0)

    errors = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert [record.getMessage() for record in errors] == ["the spawned task failed: KeyError: 'spawned'"]
    assert errors[0].exc_info is not None
    assert tasks.failures[tasks.TASK] == before + 1


async def test_the_same_failure_is_logged_once_and_counted_each_time(caplog: pytest.LogCaptureFixture) -> None:
    before = tasks.failures[tasks.BOUNDARY]

    def broken() -> None:
        raise ValueError("again and again")

    guarded_call = guarded(broken, "the repeated consumer")
    for _ in range(3):
        guarded_call()

    assert [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR] == [
        "the repeated consumer failed: ValueError: again and again"
    ]
    assert tasks.failures[tasks.BOUNDARY] == before + 3


async def test_a_boundary_keeps_the_failure_of_a_consumer_from_the_producer() -> None:
    heard: list[int] = []

    def consumer(value: int) -> None:
        if value == 2:
            raise RuntimeError("a bug in the consumer")
        heard.append(value)

    tell = guarded(consumer, "the consumer")
    for value in (1, 2, 3):
        tell(value)

    assert heard == [1, 3]


async def test_a_scope_cancels_and_waits_for_its_tasks() -> None:
    scope = Tasks()
    task = scope.spawn(asyncio.Event().wait(), "waits")
    assert len(scope) == 1

    scope.cancel()
    await scope.wait_closed()

    assert task.cancelled()
    assert len(scope) == 0


async def test_a_component_that_fails_starts_again_after_a_backoff_that_doubles_and_starts_over() -> None:
    loop = asyncio.get_running_loop()
    starts: list[float] = []
    runs = 0

    async def component() -> None:
        nonlocal runs
        runs += 1
        starts.append(loop.time())
        if runs == 4:
            # healthy for a while, then fails once more
            await asyncio.sleep(30)
        if runs <= 4:
            raise RuntimeError(f"failure {runs}")
        await asyncio.Event().wait()

    supervisor = Supervisor()
    begin = loop.time()
    supervisor.supervise("component", component, backoff=Backoff(1, 60), healthy_after=30)
    await asyncio.sleep(100)

    # 1, 2 and 4 s after the failures in a row; after 30 s of running the next failure waits 1 s again
    assert [round(start - begin, 3) for start in starts] == [0, 1, 3, 7, 38]
    (health,) = supervisor.health()
    assert (health.state, health.restarts, health.error) == (Health.RUNNING, 4, "RuntimeError: failure 4")
    await supervisor.stop(supervisor.names())


async def test_a_component_shows_as_backing_off_until_it_starts_again() -> None:
    changes: list[tuple[str, ...]] = []
    supervisor = Supervisor()
    supervisor.on_change = lambda: changes.append(tuple(h.state.value for h in supervisor.health()))

    async def broken_once() -> None:
        if not changes:
            raise RuntimeError("once")
        await asyncio.Event().wait()

    supervisor.supervise("meters", broken_once, backoff=Backoff(5, 60))
    await asyncio.sleep(1)
    assert [h.name for h in supervisor.unhealthy()] == ["meters"]
    await asyncio.sleep(5)

    assert changes == [("backing off",), ("running",)]
    assert supervisor.all_restarts() == {"meters": 1}
    await supervisor.stop(["meters"])


async def test_a_fatal_component_ends_after_too_many_failures_in_its_window() -> None:
    loop = asyncio.get_running_loop()

    async def broken() -> None:
        raise OSError("the device is broken")

    supervisor = Supervisor()
    begin = loop.time()
    task = supervisor.supervise("surface", broken, backoff=Backoff(1, 60), fatal=Fatal(failures=3, within=60))

    with pytest.raises(ComponentFailed, match="surface failed 3 times: OSError: the device is broken"):
        await task
    # the third failure comes after the backoffs of the first two
    assert loop.time() - begin == 3
    (health,) = supervisor.health()
    assert health.state is Health.FAILED


async def test_a_component_that_returns_has_done_its_work() -> None:
    runs = 0

    async def once() -> None:
        nonlocal runs
        runs += 1

    supervisor = Supervisor()
    await supervisor.supervise("once", once)

    assert runs == 1
    assert supervisor.health() == ()


async def test_the_tasks_left_at_the_exit_get_a_grace_and_no_more(caplog: pytest.LogCaptureFixture) -> None:
    release = asyncio.Event()

    async def stubborn() -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            # ignores its cancellation
            await release.wait()

    task = asyncio.create_task(stubborn(), name="stubborn")
    await asyncio.sleep(0)
    loop = asyncio.get_running_loop()
    start = loop.time()

    assert not await tasks.end_others(2.0)
    assert loop.time() - start == 2.0
    assert "Stopping: stubborn did not end within 2 s of their cancellation" in caplog.text
    release.set()
    await task
