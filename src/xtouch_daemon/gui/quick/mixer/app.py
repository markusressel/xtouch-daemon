"""
The mixer as an application of its own (`xtouch-mixer`): `run_mixer` shows its window (`XTouch.Mixer/MixerWindow.qml`)
until it closes. It builds nothing of the editor (no document, no forms, no pages), so it starts fast.
"""

import logging
import sys
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtGui import QIcon
from PyQt6.QtQml import QQmlApplicationEngine
from PyQt6.QtQuick import QQuickWindow
from PyQt6.QtWidgets import QApplication

from xtouch_daemon.gui.quick.app import QmlError, cache_qml_in_memory, name_application
from xtouch_daemon.gui.quick.engine import make_engine
from xtouch_daemon.gui.quick.mixer.backend import Mixer, MixerDeps
from xtouch_daemon.system import instance

log = logging.getLogger(__name__)

MIXER_ICON = Path(__file__).parent.parent / "images" / "mixer.svg"
"""The icon of the mixer: three strips with their meters lit, a sibling of the project's icon."""
CLIENT_NAME = "xtouch-mixer"
"""The name the mixer has on the sound server."""


def load_mixer_window(mixer: Mixer, engine: QQmlApplicationEngine) -> QQuickWindow:
    """Loads the window of the mixer into `engine`; raises `QmlError` for QML that fails."""
    problems: list[str] = []
    engine.warnings.connect(lambda warnings: problems.extend(warning.toString() for warning in warnings))
    engine.setInitialProperties({"mixer": mixer})
    engine.loadFromModule("XTouch.Mixer", "MixerWindow")
    roots = engine.rootObjects()
    if not roots or problems:
        raise QmlError("\n".join(problems) or "the window did not load")
    window = roots[0]
    assert isinstance(window, QQuickWindow)
    return window


def close_mixer_window(engine: QQmlApplicationEngine, mixer: Mixer) -> None:
    """Ends the window: the QML before the backend it binds to (see `app.close_window`)."""
    mixer.stop()
    if not sip.isdeleted(engine):
        for root in engine.rootObjects():
            if isinstance(root, QQuickWindow):
                root.close()
        sip.delete(engine)
    if not sip.isdeleted(mixer):
        sip.delete(mixer)


def run_mixer() -> int:
    """Shows the mixer until its window is closed."""
    from xtouch_daemon.audio.pulse import PulseBackend
    from xtouch_daemon.gui.quick import errors, qtlog
    from xtouch_daemon.gui.quick.window.quit import QuitWindows

    errors.install()
    qtlog.install()
    cache_qml_in_memory()
    signals = QuitWindows()
    # the theme and zoom of the GUI: both windows look alike (`mixer/settings.py` has the mixer's own)
    name_application()
    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationDisplayName("X-Touch Extender Mixer")
    qapp.setDesktopFileName(CLIENT_NAME)
    qapp.setWindowIcon(QIcon(str(MIXER_ICON)))
    mixer = Mixer(MixerDeps(lambda: PulseBackend(client_name=CLIENT_NAME), instance.socket_file()))
    signals.watch_windows(qapp, lambda: False)
    engine = make_engine()
    load_mixer_window(mixer, engine)
    mixer.start()
    code = qapp.exec()
    close_mixer_window(engine, mixer)
    return code
