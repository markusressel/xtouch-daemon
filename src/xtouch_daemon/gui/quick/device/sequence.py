"""
The model of the preview of a startup or shutdown sequence (see `SequencePreview.qml`): the 8 strips of the device,
each a `PartPreviewModel` of the whole strip, playing the sequence of the form's values on the strips of an example
(`gui.domain.sequences`) over and over, while the preview shows. With the motion off (tests, screenshots) it stands
still where `seek` puts it.
"""

from PyQt6.QtCore import QElapsedTimer, QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]

from xtouch_daemon.config.values import Pace
from xtouch_daemon.gui.domain import sequences
from xtouch_daemon.gui.domain.tokens import Motion
from xtouch_daemon.gui.quick.device.part import PartPreviewModel
from xtouch_daemon.hardware import protocol

FRAME_MS = 16
"""How often the preview draws the strips while it plays, in ms."""


class SequencePreviewModel(QObject):
    """The strips of the preview of the startup sequence (`startup`) or the shutdown sequence, and its time."""

    playingChanged = pyqtSignal(arguments=[])

    def __init__(self, startup: bool, parent: QObject | None = None) -> None:
        super().__init__(parent)  # pyright: ignore[reportArgumentType]
        self.startup = startup
        self.pace = Pace()
        self.strips = [PartPreviewModel("strip", self) for _ in range(protocol.STRIPS)]
        for index, strip in enumerate(self.strips):
            strip.view.index = index
        self.time = 0.0
        """Seconds into the sequence: up to its `duration`, then `sequences.HOLD` on how it ends."""
        self._playing = False
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._draw()

    @pyqtProperty("QVariantList", constant=True)
    def stripModels(self) -> list[QObject]:  # pyright: ignore[reportRedeclaration]
        return list(self.strips)

    @pyqtProperty(bool, notify=playingChanged)
    def playing(self) -> bool:  # pyright: ignore[reportRedeclaration]
        """Whether it plays: while the preview shows (the motion on)."""
        return self._playing

    @playing.setter
    def playing(self, playing: bool) -> None:
        playing = playing and Motion.enabled
        if playing != self._playing:
            self._playing = playing
            if playing:
                self._clock.start()
                self._timer.start()
            else:
                self._timer.stop()
            self.playingChanged.emit()

    def play(self, pace: Pace) -> None:
        """Plays `pace` from the start (a changed option shows at once)."""
        if pace != self.pace:
            self.pace = pace
            self.seek(0.0)

    @pyqtSlot()
    def replay(self) -> None:
        """From the start again."""
        self.seek(0.0)

    def seek(self, time: float) -> None:
        """Shows the strips `time` seconds into the sequence."""
        self.time = time
        if self._playing:
            self._clock.start()
        self._draw()

    def _tick(self) -> None:
        loop = sequences.duration(self.pace, self.startup) + sequences.HOLD
        self.time += self._clock.restart() / 1000
        if self.time >= loop:
            self.time = 0.0
        self._draw()

    def _draw(self) -> None:
        for strip, state in zip(self.strips, sequences.states_at(self.pace, self.startup, self.time), strict=True):
            strip.show_state(state)
