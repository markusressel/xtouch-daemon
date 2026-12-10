"""The metrics for Prometheus over HTTP (`metrics.py`), with a socket of its own on this computer."""

import asyncio
import logging
import socket
from collections.abc import Iterable

import pytest
from prometheus_client.metrics_core import GaugeMetricFamily, Metric

from xtouch_daemon.config.metrics import MetricsConfig
from xtouch_daemon.metrics import MetricsServer

pytestmark = pytest.mark.looptime(False)


def collect() -> Iterable[Metric]:
    yield GaugeMetricFamily("xtouch_answer", "The answer.", value=42)


def on(port: int = 0) -> MetricsConfig:
    """`[metrics]` on, on this computer; port 0 takes a free one (no file can say so)."""
    return MetricsConfig.model_construct(enabled=True, listen="127.0.0.1", port=port)


async def get(port: int, path: str) -> tuple[str, str]:
    """The status line and the body of a GET."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"GET {path} HTTP/1.1\r\nHost: localhost\r\n\r\n".encode())
    await writer.drain()
    answer = (await reader.read()).decode()
    writer.close()
    await writer.wait_closed()
    head, _, body = answer.partition("\r\n\r\n")
    return head.splitlines()[0], body


async def test_the_metrics_are_served_while_the_section_is_on():
    server = MetricsServer(collect, process=False)
    server.configure(on())
    await asyncio.wait_for(server.serving.wait(), 5)
    assert server.address is not None
    port = server.address[1]

    status, body = await get(port, "/metrics")
    assert status == "HTTP/1.1 200 OK"
    assert "xtouch_answer 42.0" in body
    assert (await get(port, "/metrics?x=1"))[0] == "HTTP/1.1 200 OK"
    assert (await get(port, "/other"))[0] == "HTTP/1.1 404 Not Found"

    server.configure(MetricsConfig())
    await asyncio.sleep(0.05)
    assert server.address is None
    with pytest.raises(ConnectionRefusedError):
        await get(port, "/metrics")
    await server.close()


async def test_a_port_that_is_taken_is_logged_and_the_daemon_runs_on(caplog: pytest.LogCaptureFixture):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        server = MetricsServer(collect, process=False)
        server.configure(on(taken.getsockname()[1]))
        await asyncio.sleep(0.05)
        await server.close()
    assert server.address is None
    assert "Can't serve the metrics at 127.0.0.1" in caplog.text
    assert caplog.records[-1].levelno == logging.ERROR
