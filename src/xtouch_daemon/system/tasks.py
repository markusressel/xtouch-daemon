"""
The tasks of the daemon, and what happens when one of them fails. A bug in one part must never go unseen, and must
never take the parts down that have nothing to do with it (a meter's bug must not stop the faders). Three tools:

- `spawn()` and `Tasks`: work in the background that ends (a command to the sound server, a publish to MQTT). The
  task is kept until it ended (asyncio keeps only a weak reference), and an exception is logged with its traceback
  and counted, never lost. `Tasks` is a scope: its owner cancels it (`cancel()`) and waits for it (`wait_closed()`).
- `Supervisor.supervise()`: a part that runs as long as the daemon (the sound server, the meters, the slots loop).
  It starts again after an exception, the first time `Backoff.first` seconds later, then twice as long each time up
  to `Backoff.longest`; once it ran `healthy_after` seconds, the next failure starts from the first delay again. Its
  health (`ComponentHealth`) goes to the status line of systemd, the live view and the metrics. A `Fatal` part ends
  the process after `Fatal.failures` failures within `Fatal.within` seconds, so systemd starts the daemon again: only
  parts without which the daemon is pointless (the control surface, the slots), and whose state in memory may be
  broken. A part that returns has done its work and is not started again.
- `guarded()` and `contained()`: a boundary where a producer calls its consumers (the sound server tells the strips
  what changed). A consumer's exception is logged and counted; the producer goes on, and so do the other consumers.

A task or boundary logs the same failure with its traceback once (see `report()`), then only counts it: a bug on
every snapshot of the sound server would fill the journal over weeks. A supervised component logs a line at each
failure (at most one a minute, by its backoff), with the traceback at the first of a streak.

Every call to another program (the sound server, a media player on the session bus) has a deadline, so that one that
stops answering never stops the daemon. The adapter of that program keeps it, and reports a call that missed it with
`timed_out()`: logged at the first of a streak, and counted (`timeouts`, in the metrics).
"""

import asyncio
import collections
import contextlib
import enum
import logging
from collections.abc import Awaitable, Callable, Coroutine, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

_LOGGER = logging.getLogger(__name__)

failures: collections.Counter[str] = collections.Counter()
"""Exceptions caught by the tools of this module since the start, by kind (`TASK`, `BOUNDARY`, `LOOP`)."""
TASK = "task"
"""The kind of a failure of a task of `spawn()` or `Tasks`."""
BOUNDARY = "boundary"
"""The kind of a failure of a consumer behind `guarded()` or `contained()`."""
LOOP = "loop"
"""The kind of a failure that reached the event loop (see `loop_exception_handler()`)."""

_REPORTED_MAX = 256
"""How many distinct failures `report()` remembers as logged; then it starts over (and logs each once more)."""
_reported: set[tuple[str, str, str]] = set()
_running: set[asyncio.Task[Any]] = set()
"""The tasks of `spawn()` until they ended."""


def report(what: str, error: BaseException, kind: str) -> None:
    """
    Counts the failure `error` of `what`, and logs it with its traceback the first time `what` fails this way (the
    same type and message); later ones only at debug level.
    """
    failures[kind] += 1
    key = (what, type(error).__name__, str(error))
    if key in _reported:
        _LOGGER.debug(f"{what} failed again: {describe(error)}")
        return
    if len(_reported) >= _REPORTED_MAX:
        _reported.clear()
    _reported.add(key)
    _LOGGER.error(f"{what} failed: {describe(error)}", exc_info=error)


def describe(error: BaseException) -> str:
    """The type and message of an exception: the message alone is empty for some (pulsectl's)."""
    message = str(error)
    return f"{type(error).__name__}: {message}" if message else type(error).__name__


# -- deadlines ------------------------------------------------------------------------------------------------------

timeouts: collections.Counter[str] = collections.Counter()
"""Calls to another program that got no answer within their deadline since the start, by program (`timed_out()`)."""
TIMEOUT_STREAK = 30.0
"""
Seconds a program answers after its last timeout before the next timeout is logged again: one that hangs and is
connected to again every few seconds logs once.
"""
_late: dict[str, tuple[asyncio.AbstractEventLoop, float]] = {}
"""The programs in a streak of timeouts, with the time of their last one (on the event loop that saw it)."""


def timed_out(program: str, what: str, seconds: float) -> None:
    """
    Counts a call `what` to `program` (e.g. "sound server") that got no answer within `seconds`, and logs it at
    the first timeout of a streak (see `TIMEOUT_STREAK`).
    """
    timeouts[program] += 1
    loop = asyncio.get_running_loop()
    last = _late.get(program)
    _late[program] = (loop, loop.time())
    if last is not None and last[0] is loop:
        _LOGGER.debug(f"{what}: the {program} did not answer within {seconds:g} s, again")
        return
    _LOGGER.warning(f"{what}: the {program} did not answer within {seconds:g} s")


def answered(program: str) -> None:
    """A call to `program` got its answer in time: it ends a streak of timeouts after `TIMEOUT_STREAK` seconds."""
    if (last := _late.get(program)) is None:
        return
    loop = asyncio.get_running_loop()
    if last[0] is not loop or loop.time() - last[1] >= TIMEOUT_STREAK:
        _late.pop(program, None)


STOP = "stop"
"""The name of the stop of the daemon in the metrics of timeouts: a step of it that took too long (`Steps`)."""


class Steps:
    """
    Steps that each end within their deadline, and all within `deadline` seconds from now: the stop of the daemon,
    which systemd would otherwise kill half way. A step that takes too long is cancelled and logged by its name,
    and the next one starts; once the time is up, the steps left are skipped and logged. A step that fails is logged
    (see `report()`) and the next one starts too.
    """

    def __init__(self, deadline: float) -> None:
        self._loop = asyncio.get_running_loop()
        self._end = self._loop.time() + deadline
        self.deadline = deadline

    async def step(self, what: str, step: Coroutine[Any, Any, Any], seconds: float) -> None:
        budget = min(seconds, self._end - self._loop.time())
        if budget <= 0:
            step.close()
            timeouts[STOP] += 1
            _LOGGER.error(f"Stopping: skipped {what}, the stop took {self.deadline:g} s already")
            return
        task = self._loop.create_task(step, name=f"stopping: {what}")
        done, _ = await asyncio.wait([task], timeout=budget)
        if not done:
            # not waited for: a step that hangs may not end on its cancellation either
            task.cancel()
            timeouts[STOP] += 1
            _LOGGER.error(f"Stopping: {what} took longer than {budget:g} s, the stop goes on")
        elif not task.cancelled() and (error := task.exception()) is not None:
            report(f"stopping: {what}", error, BOUNDARY)


async def end_others(grace: float) -> bool:
    """
    Cancels every task but the current one, and waits at most `grace` seconds for their end: `asyncio.run()` does so
    at its end too, but without a deadline, so a task that ignores its cancellation would hold the exit. False if some
    did not end in time; they are logged by name.
    """
    current = asyncio.current_task()
    others = [task for task in asyncio.all_tasks() if task is not current]
    for task in others:
        task.cancel()
    if not others:
        return True
    _, pending = await asyncio.wait(others, timeout=grace)
    if pending:
        names = ", ".join(sorted(task.get_name() for task in pending))
        _LOGGER.error(f"Stopping: {names} did not end within {grace:g} s of their cancellation")
        return False
    return True


# -- fire and forget ------------------------------------------------------------------------------------------------


def _done(task: asyncio.Task[Any]) -> None:
    if not task.cancelled() and (error := task.exception()) is not None:
        report(task.get_name(), error, TASK)


def spawn[T](coroutine: Coroutine[Any, Any, T], name: str) -> asyncio.Task[T]:
    """
    Runs `coroutine` in a task named `name`, kept until it ended; an exception (not a cancellation) is logged and
    counted. For a task that its owner keeps in a field, or that nobody needs to wait for.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # never awaited otherwise, and Python would warn about it
        coroutine.close()
        raise
    task = loop.create_task(coroutine, name=name)
    _running.add(task)
    task.add_done_callback(_running.discard)
    task.add_done_callback(_done)
    return task


class Tasks:
    """The tasks of one owner (`spawn()`), which it cancels (`cancel()`) and waits for (`wait_closed()`) at its end."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task[Any]] = set()

    def spawn[T](self, coroutine: Coroutine[Any, Any, T], name: str) -> asyncio.Task[T]:
        """Like `spawn()`, and the task belongs to this scope until it ended."""
        task = spawn(coroutine, name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def cancel(self) -> None:
        for task in self._tasks:
            task.cancel()

    async def wait_closed(self) -> None:
        """Waits until every task ended (cancelled or not); their exceptions are reported already."""
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def __len__(self) -> int:
        return len(self._tasks)

    def __iter__(self) -> Iterator[asyncio.Task[Any]]:
        return iter(list(self._tasks))


# -- boundaries -----------------------------------------------------------------------------------------------------


@contextlib.contextmanager
def contained(what: str) -> Iterator[None]:
    """A boundary around a block: an exception in it is logged and counted (see `report()`), not passed on."""
    try:
        yield
    except Exception as e:  # noqa: BLE001  # the boundary all others use
        report(what, e, BOUNDARY)


def guarded[**P](callback: Callable[P, None], what: str) -> Callable[P, None]:
    """`callback` behind a boundary (see `contained()`): for the producer that calls it, it never raises."""

    def call(*args: P.args, **kwargs: P.kwargs) -> None:
        with contained(what):
            callback(*args, **kwargs)

    return call


def loop_exception_handler(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """
    For `loop.set_exception_handler()`: what still reaches the event loop (a callback of `call_soon()` that raised,
    a task of another library whose exception nobody retrieved) is counted, and logged as asyncio would.
    """
    failures[LOOP] += 1
    loop.default_exception_handler(context)


# -- supervision ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Backoff:
    """Seconds before a component starts again: `first`, then twice as long after each failure, up to `longest`."""

    first: float = 1.0
    longest: float = 60.0

    def delay(self, failures: int) -> float:
        """The delay after the `failures`-th failure in a row (from 1)."""
        return min(self.longest, self.first * 2 ** (failures - 1))


@dataclass(frozen=True)
class Fatal:
    """A component that ends the process after `failures` failures within `within` seconds."""

    failures: int = 5
    within: float = 60.0


HEALTHY_AFTER = 30.0
"""Seconds a component runs before its next failure counts as the first one again (the backoff starts over)."""


class Health(enum.StrEnum):
    RUNNING = "running"
    BACKING_OFF = "backing off"
    """It failed and starts again after its backoff."""
    FAILED = "failed"
    """A fatal component that failed too often: the process ends."""


@dataclass(frozen=True)
class ComponentHealth:
    name: str
    state: Health
    restarts: int
    """How often it started again since the daemon started."""
    error: str | None
    """The last failure (`describe()`), None for none."""
    since: float
    """When it got into `state` (the time of the event loop)."""


class ComponentFailed(Exception):
    """A fatal component failed too often (see `Fatal`): the daemon ends, and systemd starts it again."""


class _Component:
    def __init__(self, name: str, on_change: Callable[[], None]) -> None:
        self.name = name
        self.state = Health.RUNNING
        self.restarts = 0
        self.error: str | None = None
        self.since = asyncio.get_running_loop().time()
        self._on_change = on_change

    def enter(self, state: Health) -> None:
        if state != self.state:
            self.state = state
            self.since = asyncio.get_running_loop().time()
            with contained("telling the health of a component"):
                self._on_change()

    def health(self) -> ComponentHealth:
        return ComponentHealth(self.name, self.state, self.restarts, self.error, self.since)


async def restarting(
    name: str,
    run: Callable[[], Awaitable[None]],
    *,
    backoff: Backoff = Backoff(),
    healthy_after: float = HEALTHY_AFTER,
    fatal: Fatal | None = None,
    component: _Component | None = None,
) -> None:
    """
    Runs `run()`, and again after each exception with `backoff`, until it returns or is cancelled. With `fatal`,
    raises ComponentFailed once it failed too often. `component` keeps its health (see `Supervisor`).
    """
    loop = asyncio.get_running_loop()
    streak = 0
    recent: collections.deque[float] = collections.deque()
    while True:
        started = loop.time()
        try:
            await run()
        except Exception as e:  # noqa: BLE001  # a supervisor: restarts what failed, see the docstring
            error = e
        else:
            return
        now = loop.time()
        streak = 1 if now - started >= healthy_after else streak + 1
        if component is not None:
            component.restarts += 1
            component.error = describe(error)
        if fatal is not None:
            recent.append(now)
            while recent and now - recent[0] > fatal.within:
                recent.popleft()
            if len(recent) >= fatal.failures:
                if component is not None:
                    component.enter(Health.FAILED)
                _LOGGER.critical(
                    f"{name} failed {len(recent)} times within {fatal.within:g} s, the daemon ends: {describe(error)}",
                    exc_info=error,
                )
                raise ComponentFailed(f"{name} failed {len(recent)} times: {describe(error)}") from error
        delay = backoff.delay(streak)
        # the traceback once per streak: a part that keeps failing logs a line each time
        _LOGGER.error(
            f"{name} failed, it starts again in {delay:g} s: {describe(error)}", exc_info=error if streak == 1 else None
        )
        if component is not None:
            component.enter(Health.BACKING_OFF)
        await asyncio.sleep(delay)
        if component is not None:
            component.enter(Health.RUNNING)


class Supervisor:
    """
    The long-lived components of the daemon (see `supervise()`), by name. `on_change` is called when the health of
    one changed.
    """

    def __init__(self, on_change: Callable[[], None] = lambda: None) -> None:
        self.on_change = on_change
        self._components: dict[str, tuple[_Component, asyncio.Task[None]]] = {}
        self._ended: collections.Counter[str] = collections.Counter()
        """How often the components that were replaced or ended started again."""

    def supervise(
        self,
        name: str,
        run: Callable[[], Awaitable[None]],
        *,
        backoff: Backoff = Backoff(),
        healthy_after: float = HEALTHY_AFTER,
        fatal: Fatal | None = None,
    ) -> asyncio.Task[None]:
        """
        Runs the component `name` (`run()`, see `restarting()`) until `stop()`; it replaces (cancels) one of the same
        name. With `fatal`, the task ends with ComponentFailed when the component failed too often: the daemon waits
        for it and ends.
        """
        if (old := self._components.pop(name, None)) is not None:
            old[1].cancel()
        component = _Component(name, self.on_change)

        async def keep() -> None:
            try:
                await restarting(
                    name, run, backoff=backoff, healthy_after=healthy_after, fatal=fatal, component=component
                )
            finally:
                if component.restarts:
                    self._ended[name] += component.restarts
                if self._components.get(name, (None,))[0] is component and component.state is not Health.FAILED:
                    # it returned, or was cancelled: no health to tell anymore
                    del self._components[name]

        task = asyncio.get_running_loop().create_task(keep(), name=name)
        self._components[name] = (component, task)
        return task

    def task(self, name: str) -> asyncio.Task[None] | None:
        entry = self._components.get(name)
        return entry[1] if entry is not None else None

    def health(self) -> tuple[ComponentHealth, ...]:
        return tuple(component.health() for component, _ in self._components.values())

    def unhealthy(self) -> tuple[ComponentHealth, ...]:
        """The components that don't run right now: backing off, or failed."""
        return tuple(health for health in self.health() if health.state is not Health.RUNNING)

    def all_restarts(self) -> dict[str, int]:
        """How often each component started again since the daemon started, those that run now included."""
        totals = collections.Counter(self._ended)
        for component, task in self._components.values():
            if not task.done() and component.restarts:
                totals[component.name] += component.restarts
        return dict(totals)

    async def stop(self, names: Iterable[str], patience: float | None = None) -> None:
        """
        Cancels the components `names` and waits until they ended, at most `patience` seconds; one that doesn't end
        by then is logged and left.
        """
        tasks = {entry[1]: name for name in names if (entry := self._components.get(name)) is not None}
        for task in tasks:
            task.cancel()
        if not tasks:
            return
        _, pending = await asyncio.wait(tasks, timeout=patience)
        for task in pending:
            _LOGGER.error(f"{tasks[task]} did not end within {patience:g} s of its cancellation")
        for task, name in tasks.items():
            if task.done() and self._components.get(name, (None, None))[1] is task:
                del self._components[name]

    def names(self) -> tuple[str, ...]:
        return tuple(self._components)
