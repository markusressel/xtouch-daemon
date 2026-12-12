"""`[boost]`: the outputs and inputs that get louder, through a filter of the daemon with a limiter (`audio.boost`)."""

from xtouch_daemon.config.base import Model
from xtouch_daemon.config.values import Boost


class BoostConfig(Model):
    """Outputs and inputs that get louder, with a limiter that keeps the peaks below full scale."""

    outputs: dict[str, Boost] = {}  # noqa: RUF012 - a pydantic model, which copies the default
    """
    Decibels each output gets louder; a limiter keeps the peaks below full scale. The keys are node names or
    descriptions, with `*` and `?` as wildcards. A node name wins over other keys, else the first key that matches; 0 is
    none. E.g. 10 for quiet speakers.
    """
    inputs: dict[str, Boost] = {}  # noqa: RUF012 - a pydantic model, which copies the default
    """
    Decibels each input gets louder; a limiter keeps the peaks below full scale. The keys are node names or
    descriptions, with `*` and `?` as wildcards. A node name wins over other keys, else the first key that matches; 0 is
    none. E.g. 10 for a quiet microphone.
    """
