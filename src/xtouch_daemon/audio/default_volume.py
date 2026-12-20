"""
The volume of an application that plays for the first time (`behavior.new_app_volume`). WirePlumber restores the
volume it saved for each application; for one without a saved volume it uses its setting
`node.stream.default-playback-volume`. `DefaultVolume` sets that setting with `wpctl` and saves it in WirePlumber, so
it holds while the daemon is stopped too. Without the option the daemon leaves WirePlumber's setting alone.
"""

import logging
from collections.abc import Awaitable, Callable, Sequence

from xtouch_daemon.system.commands import CommandError, run_program
from xtouch_daemon.system.tasks import Tasks

_LOGGER = logging.getLogger(__name__)

COMMAND = "wpctl"
SETTING = "node.stream.default-playback-volume"
"""WirePlumber's volume of a playback stream whose application has no saved volume."""


def setting_value(percent: int) -> str:
    """
    The value of `SETTING` for `percent`: WirePlumber's volumes are linear, the percent of the daemon (and of
    pavucontrol) are PulseAudio's cubic scale, so 50 % is 0.125.
    """
    return f"{(percent / 100) ** 3:.6f}"


class DefaultVolume:
    """Sets WirePlumber's volume of new applications when the configuration asks for another one."""

    def __init__(self, tasks: Tasks, run: Callable[[Sequence[str]], Awaitable[None]] = run_program) -> None:
        """`tasks` own the runs of `wpctl`; `run` runs a program to its end (tests give a fake)."""
        self._tasks = tasks
        self._run = run
        self._set: int | None = None
        """The percent set last; None before the first, or after it failed."""

    def want(self, percent: int | None) -> None:
        """Sets `percent` (None: leaves WirePlumber's setting as it is), unless it is set already."""
        if percent is None or percent == self._set:
            return
        self._set = percent
        self._tasks.spawn(self._apply(percent), "volume of new applications")

    async def _apply(self, percent: int) -> None:
        try:
            await self._run([COMMAND, "settings", "--save", SETTING, setting_value(percent)])
        except CommandError as e:
            # the next configuration tries again
            if self._set == percent:
                self._set = None
            _LOGGER.warning(f"Can't set the volume of new applications to {percent}%: {e}")
            return
        _LOGGER.info(f"New applications start at {percent}%")
