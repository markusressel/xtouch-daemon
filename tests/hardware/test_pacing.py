"""Pacing of what goes to the device: a burst up to its budget, then a steady pace, newer messages replace older."""

import asyncio

from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.pacing import Paced


class Recorded:
    def __init__(self) -> None:
        self.written: list[tuple[float, bytes]] = []
        self.closed = False

    @property
    def is_open(self) -> bool:
        return not self.closed

    def write(self, data: bytes) -> None:
        self.written.append((asyncio.get_running_loop().time(), data))

    async def drain(self, max_wait: float = 1.0) -> None:
        pass

    def close(self) -> None:
        self.closed = True


async def test_a_burst_goes_at_once_up_to_the_budget_then_at_the_pace_and_newer_messages_replace_older() -> None:
    inner = Recorded()
    paced = Paced(inner, burst=30, rate=1000)
    start = asyncio.get_running_loop().time()
    texts = [protocol.lcd_text(strip, 0, f"strip {strip}") for strip in range(4)]  # 15 bytes each
    for text in texts:
        paced.write(text)
    # the fader of strip 1 twice while it waits: only the newer value goes, in the place of the older
    paced.write(protocol.fader(0, 100))
    paced.write(protocol.fader(0, 200))
    await paced.drain()

    assert [data for _, data in inner.written] == [*texts, protocol.fader(0, 200)]
    times = [round((at - start) * 1000) for at, _ in inner.written]
    # two texts at once (30 bytes), then 15 ms per text and 3 ms for the fader
    assert times == [0, 0, 15, 30, 33]
