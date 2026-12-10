"""`[metrics]`: the metrics of the daemon for Prometheus, served over HTTP (see `metrics.py`)."""

from typing import Annotated

from pydantic import Field

from xtouch_daemon.config.base import Model

METRICS_PORT = 9798
"""The port of the metrics, by default."""


class MetricsConfig(Model):
    """The metrics of the daemon for Prometheus."""

    enabled: bool = False
    """Serves the metrics of the daemon for Prometheus, at `http://<listen>:<port>/metrics`."""
    listen: str = "127.0.0.1"
    """
    The address the metrics are served at. `127.0.0.1` keeps them on this computer; `0.0.0.0` serves them to every
    network it is in, e.g. for Prometheus on another machine.
    """
    port: Annotated[int, Field(ge=1, le=65535)] = METRICS_PORT
    """The TCP port of the metrics."""
