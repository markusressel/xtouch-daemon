"""
EasyEffects, the effects app for PipeWire, through the local socket it listens on while it runs
(`$XDG_RUNTIME_DIR/EasyEffectsServer`, the one its own command line talks to): a line per command, some answered by a
line. The buttons of `{ easyeffects = ... }` (`config.bindings.EasyEffectsBinding`) switch it, their LEDs follow it.

EasyEffects tells no changes, so `EasyEffects` asks what is watched every `every` seconds, and at once after a press.
Without a running EasyEffects nothing answers (and nothing starts it, unlike its command line): the LEDs are dark.
"""

import asyncio
import contextlib
import logging
import os
from collections.abc import Callable
from pathlib import Path

from xtouch_daemon.config.bindings import EasyEffectsBinding
from xtouch_daemon.system.tasks import spawn

_LOGGER = logging.getLogger(__name__)

SOCKET_NAME = "EasyEffectsServer"
"""The name of the socket of EasyEffects in the runtime directory."""
POLL_EVERY = 1.0
"""Seconds from one round of questions to the next."""
ANSWER_TIMEOUT = 0.5
"""Seconds EasyEffects may take to answer a question."""

_SWITCHES: dict[str, tuple[str, str, str]] = {
    # what is switched: the question, the answer while it is on, the command that toggles it
    "effects": ("get_global_bypass", "2", "toggle_global_bypass"),
    "audio_sharing": ("get_audio_sharing", "1", "toggle_audio_sharing"),
    "microphone_monitoring": ("get_microphone_monitoring", "1", "toggle_microphone_monitoring"),
}


def socket_path() -> Path:
    """Where EasyEffects listens: in the runtime directory of the user."""
    return Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / SOCKET_NAME


def question_of(binding: EasyEffectsBinding) -> str:
    """What to ask EasyEffects for the state of a binding."""
    if binding.easyeffects == "preset":
        return f"get_last_loaded_preset:{binding.pipeline}"
    return _SWITCHES[binding.easyeffects][0]


def command_of(binding: EasyEffectsBinding) -> str:
    """What a press of a binding tells EasyEffects: toggle the switch, or load the preset."""
    if binding.easyeffects == "preset":
        return f"load_preset:{binding.pipeline}:{binding.preset}"
    return _SWITCHES[binding.easyeffects][2]


def is_on(binding: EasyEffectsBinding, answer: str) -> bool:
    """Whether the answer to `question_of()` means on: the switch is on, or the preset is the one loaded last."""
    if binding.easyeffects == "preset":
        return answer == binding.preset
    return answer == _SWITCHES[binding.easyeffects][1]


class EasyEffects:
    """
    The connection to EasyEffects: the answers to the questions that are watched (`watch()`), kept fresh while
    anything watches, and the presses (`press()`). One question per connection, as its command line does.
    """

    def __init__(self, path: Path | None = None, every: float = POLL_EVERY) -> None:
        self.path = path if path is not None else socket_path()
        self.every = every
        self._listeners: dict[str, list[Callable[[], None]]] = {}
        self._answers: dict[str, str | None] = {}
        self._asked = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def answer(self, binding: EasyEffectsBinding) -> str | None:
        """The last answer to the question of the binding; None while EasyEffects does not answer."""
        return self._answers.get(question_of(binding))

    def watch(self, binding: EasyEffectsBinding, listener: Callable[[], None]) -> None:
        """Calls `listener` when the answer for the binding changed, until `unwatch()`."""
        self._listeners.setdefault(question_of(binding), []).append(listener)
        self._asked.set()
        if self._task is None or self._task.done():
            with contextlib.suppress(RuntimeError):  # without a running loop (a test of a model) nothing is asked
                self._task = spawn(self._ask_all(), "easyeffects")

    def unwatch(self, binding: EasyEffectsBinding, listener: Callable[[], None]) -> None:
        question = question_of(binding)
        listeners = self._listeners.get(question, [])
        if listener in listeners:
            listeners.remove(listener)
        if not listeners:
            self._listeners.pop(question, None)
            self._answers.pop(question, None)

    async def press(self, binding: EasyEffectsBinding) -> bool:
        """Tells EasyEffects what a press does; False if it does not run. Then it asks again, for the LEDs."""
        try:
            await self._tell(command_of(binding))
        except OSError, TimeoutError:
            return False
        self._asked.set()
        return True

    async def close(self) -> None:
        """Stops asking."""
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _ask_all(self) -> None:
        while True:
            self._asked.clear()
            for question in list(self._listeners):
                answer = await self._ask(question)
                if question in self._listeners and answer != self._answers.get(question):
                    self._answers[question] = answer
                    for listener in list(self._listeners[question]):
                        listener()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._asked.wait(), self.every if self._listeners else None)

    async def _ask(self, question: str) -> str | None:
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_unix_connection(self.path), ANSWER_TIMEOUT)
        except OSError, TimeoutError:
            return None
        try:
            writer.write(f"{question}\n".encode())
            await writer.drain()
            # the answers of the switches end without a line break: one read takes what comes
            answer = await asyncio.wait_for(reader.read(256), ANSWER_TIMEOUT)
            return answer.decode(errors="replace").strip()
        except OSError, TimeoutError:
            return None
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()

    async def _tell(self, command: str) -> None:
        reader, writer = await asyncio.wait_for(asyncio.open_unix_connection(self.path), ANSWER_TIMEOUT)
        del reader
        try:
            writer.write(f"{command}\n".encode())
            await writer.drain()
        finally:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()
