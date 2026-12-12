"""
The mixer as an application of its own (`xtouch-mixer`): `run_mixer` shows its window (`XTouch.Mixer/MixerWindow.qml`)
until it closes. It builds nothing of the editor (no document, no forms, no pages), so it starts fast. Its zoom is
the GUI's (one setting); a new zoom starts the window again, as in the GUI (`app.run_quick`).
"""

import gc
import logging
import os
import sys
from pathlib import Path

from PyQt6 import sip
from PyQt6.QtGui import QIcon
from PyQt6.QtQml import QQmlApplicationEngine
from PyQt6.QtQuick import QQuickWindow
from PyQt6.QtWidgets import QApplication

from xtouch_daemon.gui.domain.mixer_levels import APPLICATION
from xtouch_daemon.gui.quick.app import SCALE_FACTOR, QmlError, cache_qml_in_memory, name_application, scale_for
from xtouch_daemon.gui.quick.engine import make_engine
from xtouch_daemon.gui.quick.mixer.backend import Mixer, MixerDeps
from xtouch_daemon.system import instance

log = logging.getLogger(__name__)

MIXER_ICON = Path(__file__).parent.parent / "images" / "mixer.svg"
"""The icon of the mixer: three strips with their meters lit, a sibling of the project's icon."""
CLIENT_NAME = APPLICATION
"""The name the mixer has on the sound server."""


def load_mixer_window(mixer: Mixer, engine: QQmlApplicationEngine, strict: bool = True) -> QQuickWindow:
    """
    Loads the window of the mixer into `engine`; raises `QmlError` for QML that fails. `strict` (the tests) fails on
    any warning too; the real window only logs them: a warning of the desktop (e.g. a key bound twice) must not keep
    it from starting.
    """
    problems: list[str] = []
    engine.warnings.connect(lambda warnings: problems.extend(warning.toString() for warning in warnings))
    engine.setInitialProperties({"mixer": mixer})
    engine.loadFromModule("XTouch.Mixer", "MixerWindow")
    roots = engine.rootObjects()
    if not roots or (strict and problems):
        raise QmlError("\n".join(problems) or "the window did not load")
    for problem in problems:
        log.warning("The window of the mixer: %s", problem)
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


def config_path() -> Path:
    """The configuration file of the daemon that runs, else the default one: where the boosts go."""
    from xtouch_daemon.config.files import default_config_path

    running = instance.running()
    return running.config if running is not None else default_config_path()


def run_mixer() -> int:
    """Shows the mixer until its window is closed; a new zoom starts the next window at once."""
    from xtouch_daemon.audio.media import MprisPlayers
    from xtouch_daemon.audio.pins import PinningBackend
    from xtouch_daemon.gui.quick import errors, qtlog
    from xtouch_daemon.gui.quick.settings import load_zoom
    from xtouch_daemon.gui.quick.window.quit import QuitWindows

    errors.install()
    qtlog.install()
    cache_qml_in_memory()
    signals = QuitWindows()
    own = os.environ.get(SCALE_FACTOR)
    while True:
        # the theme and zoom of the GUI: both windows look alike (`mixer/settings.py` has the mixer's own)
        name_application()
        os.environ[SCALE_FACTOR] = scale_for(load_zoom(), own)
        qapp = QApplication(sys.argv[:1])
        qapp.setApplicationDisplayName("X-Touch Extender Mixer")
        qapp.setDesktopFileName(CLIENT_NAME)
        qapp.setWindowIcon(QIcon(str(MIXER_ICON)))
        mixer = Mixer(
            MixerDeps(
                lambda: PinningBackend(client_name=CLIENT_NAME),
                instance.socket_file(),
                players=MprisPlayers,
                config_path=config_path,
            )
        )
        signals.watch_windows(qapp, lambda: False)
        engine = make_engine()
        load_mixer_window(mixer, engine, strict=False)
        mixer.start()
        code = qapp.exec()
        rezoom = mixer.rezoom
        close_mixer_window(engine, mixer)
        if rezoom is None:
            return code
        # Qt allows one application at a time: this one goes before the next one starts
        sip.delete(qapp)
        gc.collect()
