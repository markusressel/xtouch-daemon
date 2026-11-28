"""
What the window knows about the sound server: the names its forms suggest, read in a thread (`AudioLoader`), the pill
of the footer and its popover. `SoundServer` is `shell.sound`.
"""

from typing import TYPE_CHECKING, Any

from xtouch_daemon.audio.model import DISCONNECTED, AudioState
from xtouch_daemon.gui.domain import sources
from xtouch_daemon.gui.domain.status import Tone
from xtouch_daemon.gui.quick.details import Content, Details
from xtouch_daemon.gui.quick.window.audio_loader import AudioLoader
from xtouch_daemon.gui.quick.window.footer import AUDIO_ICONS, audio_pill, more
from xtouch_daemon.gui.quick.window.popovers import audio_content

if TYPE_CHECKING:
    from xtouch_daemon.gui.quick.window.shell import Shell

READING = "Reading the sound server…"


class SoundServer:
    """See the module."""

    def __init__(self, shell: Shell, audio: AudioState) -> None:
        self.shell = shell
        self.audio = audio
        """What the sound server has, or `DISCONNECTED` until it was read (or when it can't be)."""
        self.error: str | None = None
        self.pill: dict[str, Any] = audio_pill(READING)
        """The pill of the footer, always complete (see `footer.audio_pill`)."""
        self.loader = AudioLoader(shell.app.deps.read_audio)
        self.loader.loaded.connect(self._loaded)
        self.loader.failed.connect(self._failed)
        self.details = Details(self._content, shell.rich, shell)
        """The popover of the pill."""

    def start(self) -> None:
        """Reads the sound server, and follows it when the dependencies say so."""
        self.load()
        follow = self.shell.app.deps.follow_audio
        if follow is not None:
            # the pill and its popover follow the sound server
            self.loader.follow(follow)

    def load(self) -> None:
        """Reads the sound server again."""
        self.pill = audio_pill(READING)
        self.shell.show_audio_pill(self.pill)
        self.loader.load()

    def stop(self) -> None:
        self.loader.stop()

    def _loaded(self, state: AudioState) -> None:
        self.audio = state
        self.error = None
        summary = sources.summary(state)
        tip = f"What the GUI read from the sound server: {summary}, the names the forms suggest."
        self.pill = audio_pill(
            "Sound server",
            tip=more(tip),
            parts=[{"icon": AUDIO_ICONS[thing], "count": str(number)} for thing, number in sources.counts(state)],
            name=f"Sound server: {summary}",
        )
        self._done()

    def _failed(self, message: str) -> None:
        self.audio = DISCONNECTED
        self.error = message
        self.pill = audio_pill("Sound server not reachable: type names by hand", Tone.WARN.value, more(message))
        self._done()

    def _done(self) -> None:
        self.shell.sound_changed()
        self.details.refresh_if_open()
        self.shell.refresh_preview()

    def _content(self) -> Content:
        return audio_content(self.audio, self.error, self.load)
