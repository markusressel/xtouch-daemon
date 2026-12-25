"""What the strips need from the sound server. `PulseBackend` is the real one, the tests use a fake."""

from collections.abc import Callable
from typing import Protocol

from xtouch_daemon.audio.model import AudioState, Direction
from xtouch_daemon.config.values import HideStreams


class AudioBackend(Protocol):
    async def run(self, on_state: Callable[[AudioState], None]) -> None:
        """
        Calls `on_state` with the current state, and again after every change, for as long as it runs (forever). A
        lost connection to the sound server is reported as `DISCONNECTED` and made again.
        """
        ...

    def set_hide_streams(self, hide: HideStreams) -> None:
        """The streams that are no applications from now on (`behavior.hide_streams`); a new state follows."""
        ...

    async def set_device_volume(self, direction: Direction, name: str, percent: int, *, raw: bool = False) -> None:
        """
        The volume of a device. A device with a boost (`audio.boost`) is the sink or source of its boost; `raw`: the
        device itself, past its boost. The same for `raw` of the other commands.
        """
        ...

    async def set_device_mute(self, direction: Direction, name: str, muted: bool, *, raw: bool = False) -> None: ...

    async def set_device_balance(self, direction: Direction, name: str, balance: float) -> None:
        """-1 (only left) .. 0 (centered) .. 1 (only right), keeping the volume."""
        ...

    async def set_default(self, direction: Direction, name: str, *, raw: bool = False) -> None:
        """Makes the device the default. The streams follow it."""
        ...

    async def set_device_port(self, direction: Direction, name: str, port: str) -> None:
        """Switches the device to the port (by its name), e.g. from the speakers to the headphone jack."""
        ...

    async def set_card_profile(self, card: str, profile: str, muted: bool | None = None) -> None:
        """
        Switches the card to the profile (by its name): its devices change, e.g. from analog to digital output. When
        the switch makes the new output the default, `muted` mutes or unmutes it first (None: as it is).
        """
        ...

    async def set_stream_volume(self, index: int, percent: int) -> None: ...

    async def set_stream_mute(self, index: int, muted: bool) -> None: ...

    async def set_stream_balance(self, index: int, balance: float) -> None: ...

    async def move_stream(self, index: int, sink: str, *, raw: bool = False) -> None:
        """Lets the stream play to the output `sink` (a node name)."""
        ...

    async def move_capture(self, index: int, source: str, *, raw: bool = False) -> None:
        """Lets the recording record the input `source` (a node name)."""
        ...

    async def move_to_node(self, direction: Direction, index: int, node: int) -> None:
        """
        Lets a stream play to (a recording record) the sink or source with the index `node`: one of two with the same
        name (a filter a daemon before left behind, and the daemon's own).
        """
        ...

    async def unload_module(self, index: int) -> None:
        """Unloads a module of the sound server, and with it its nodes (a hold sink left behind)."""
        ...


class AudioCommandError(Exception):
    """A command the sound server did not carry out, e.g. because the device went away meanwhile."""
