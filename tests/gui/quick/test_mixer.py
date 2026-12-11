"""The page Mixer: one happy path, against a fake sound server in the mixer's own thread."""

import asyncio
from collections.abc import Callable
from typing import Any

from PyQt6.QtQuick import QQuickItem

from tests.gui.quick.conftest import MakeUi
from xtouch_daemon.audio.model import AudioState, Device, Direction, Stream

AUDIO = AudioState(
    outputs=(Device("speaker", "Speaker", Direction.OUTPUT, 50, False, True),),
    streams=(Stream(1, "Firefox", "firefox", 72, False, False, 0.0, sink="speaker", media="YouTube"),),
    default_output="speaker",
)


class FakeMixer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        on_state(AUDIO)
        await asyncio.Event().wait()

    def __getattr__(self, name: str) -> Callable[..., Any]:
        async def call(*args: Any) -> None:
            self.calls.append((name, args))

        return call


def inside(item: QQuickItem, name: str) -> QQuickItem:
    stack = list(item.childItems())
    while stack:
        child = stack.pop()
        if child.objectName() == name:
            return child
        stack.extend(child.childItems())
    raise AssertionError(f"no {name!r} in {item.objectName()!r}")


def test_a_stream_shows_and_its_mute_reaches_the_sound_server(make_ui: MakeUi):
    fake = FakeMixer()
    ui = make_ui(mixer_backend=lambda: fake, start_page="mixer")
    try:
        row = ui.item("mixer_row_s:1")
        assert inside(row, "volume").property("value") == 72

        ui.click(inside(row, "mute"))

        ui.wait_until(lambda: fake.calls == [("set_stream_mute", (1, True))])
    finally:
        ui.app.mixer.stop()
