"""
The metrics of the daemon for Prometheus (`[metrics]`): `MetricsServer` serves them over HTTP at `/metrics`, in the
text format of Prometheus. The daemon's own metrics are read from it at each scrape (`collect`, see
`daemon/metrics.py`); with `process`, those of the process too (CPU, memory, open files, Python's garbage collector).
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable, Iterable

from prometheus_client import CollectorRegistry, GCCollector, PlatformCollector, ProcessCollector
from prometheus_client.exposition import CONTENT_TYPE_LATEST, generate_latest
from prometheus_client.metrics_core import Metric
from prometheus_client.registry import Collector

from xtouch_daemon.config.metrics import MetricsConfig
from xtouch_daemon.system.tasks import spawn

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = 5.0
"""Seconds a client has to send its request."""
REQUEST_LIMIT = 8192
"""The most bytes of a request (its line and headers): a scrape sends a few hundred."""
INDEX = b'<html><body><a href="/metrics">Metrics</a> of xtouch-daemon</body></html>\n'


class _Readings(Collector):
    """The metrics of the daemon, read at each scrape."""

    def __init__(self, collect: Callable[[], Iterable[Metric]]) -> None:
        self._collect = collect

    def collect(self) -> Iterable[Metric]:
        return self._collect()


class MetricsServer:
    """
    Serves the metrics while `[metrics]` is on: `configure()` starts, moves or stops the server, `close()` stops it.
    A port that is taken is logged; the daemon runs on without metrics.
    """

    def __init__(self, collect: Callable[[], Iterable[Metric]], process: bool = True) -> None:
        self.registry = CollectorRegistry(auto_describe=False)
        self.registry.register(_Readings(collect))
        if process:
            ProcessCollector(registry=self.registry)
            PlatformCollector(registry=self.registry)
            GCCollector(registry=self.registry)
        self._section = MetricsConfig()
        self._task: asyncio.Task[None] | None = None
        self.address: tuple[str, int] | None = None
        """Where the metrics are served now (the port the system gave for port 0), None while they are not."""
        self.serving = asyncio.Event()
        """Set while the server takes connections."""

    def configure(self, section: MetricsConfig) -> None:
        """Serves the metrics as `section` says: a server that runs and is still right stays."""
        if section == self._section and (self._task is not None) == section.enabled:
            return
        self._section = section
        self._stop()
        if section.enabled:
            self._task = spawn(self._serve(section), "metrics")

    async def close(self) -> None:
        task = self._stop()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    def _stop(self) -> asyncio.Task[None] | None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
        return task

    async def _serve(self, section: MetricsConfig) -> None:
        try:
            server = await asyncio.start_server(self._answer, section.listen, section.port, limit=REQUEST_LIMIT)
        except OSError as e:
            _LOGGER.error(f"Can't serve the metrics at {section.listen}:{section.port}: {e.strerror or e}")
            return
        try:
            host, port = server.sockets[0].getsockname()[:2]
            self.address = (host, port)
            _LOGGER.info(f"Serving the metrics at http://{section.listen}:{port}/metrics")
            self.serving.set()
            await server.serve_forever()
        finally:
            self.serving.clear()
            self.address = None
            server.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(server.wait_closed(), REQUEST_TIMEOUT)

    async def _answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """One request: the metrics at `/metrics`, a link to them at `/`, nothing else."""
        try:
            try:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), REQUEST_TIMEOUT)
            except TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError:
                return
            method, path = _request_line(head)
            if method not in ("GET", "HEAD"):
                status, kind, body = "405 Method Not Allowed", "text/plain", b"GET only\n"
            elif path == "/metrics":
                status, kind, body = "200 OK", CONTENT_TYPE_LATEST, generate_latest(self.registry)
            elif path == "/":
                status, kind, body = "200 OK", "text/html", INDEX
            else:
                status, kind, body = "404 Not Found", "text/plain", b"Not found: the metrics are at /metrics\n"
            header = (
                f"HTTP/1.1 {status}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
            )
            writer.write(header.encode() + (body if method != "HEAD" else b""))
            await writer.drain()
        except ConnectionError:
            pass
        finally:
            writer.close()
            with contextlib.suppress(ConnectionError):
                await writer.wait_closed()


def _request_line(head: bytes) -> tuple[str, str]:
    """The method and the path (without a query) of a request, ("", "") for a line that is not one."""
    parts = head.split(b"\r\n", 1)[0].decode("latin-1").split()
    if len(parts) < 2:
        return "", ""
    return parts[0], parts[1].split("?", 1)[0]
