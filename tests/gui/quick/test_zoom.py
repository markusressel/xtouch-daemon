"""Zooming the window in Qt Quick, which takes a new application that goes on where the old one was."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from PyQt6.QtCore import QProcess, QRect, Qt
from PyQt6.QtWidgets import QApplication

from tests.gui.quick import test_menu
from tests.gui.quick.conftest import MakeUi
from tests.support.dialogs import FakeDialogs
from tests.support.quick import Ui
from xtouch_daemon.audio.model import DISCONNECTED
from xtouch_daemon.gui.quick import app as app_module
from xtouch_daemon.gui.quick.app import QML_CACHE, App, cache_qml_in_memory
from xtouch_daemon.gui.quick.settings import load_zoom
from xtouch_daemon.gui.quick.window.session import Session

CTRL = Qt.KeyboardModifier.ControlModifier


def edit(ui: Ui) -> None:
    ui.app.editor.document.set(("behavior", "encoder_step"), 3)
    ui.app.editor.edited()
    ui.settle()


def test_a_new_zoom_takes_a_new_window_that_goes_on_where_this_one_was(make_ui: MakeUi, ui: Ui, dialogs: FakeDialogs):
    shell = ui.app.shell
    edit(ui)
    ui.app.showPage("states")
    assert shell.zoom == 1.0

    # the same zoom: nothing to do
    shell.zoom_to(1.0)
    assert shell.rezoom is None
    # Ctrl++ closes without asking about the changes: they go to the next window
    test_menu.KEYS.keyClick(ui.window, Qt.Key.Key_Plus, CTRL)
    ui.settle()
    assert shell.rezoom == 1.1
    assert not ui.window.isVisible()
    assert dialogs.shown == []
    assert load_zoom() == 1.1

    session = shell.last_session
    assert session is not None
    assert (session.page, session.maximized) == ("states", False)
    assert session.history is ui.app.editor.history
    ratio = ui.window.devicePixelRatio()
    assert session.geometry.width() == round(1280 * ratio)

    after = make_ui(session=session, document=ui.app.editor.document)
    assert after.app.shell.zoom == 1.1
    assert after.app.editor.history is session.history
    assert after.app.editor.document.modified
    assert after.app.editor.history.can_undo
    assert after.app.page == "states"


def test_run_quick_starts_again_for_a_new_zoom(
    path: Path, monkeypatch: pytest.MonkeyPatch, qapp: QApplication, dialogs: FakeDialogs
):
    from xtouch_daemon.gui.quick import errors

    apps: list[App] = []
    sessions: list[Session | None] = []
    original = App.__init__

    def init(app: App, deps: app_module.Dependencies) -> None:
        original(app, deps)
        deps.dialogs = dialogs
        apps.append(app)
        sessions.append(deps.session)

    monkeypatch.setattr(App, "__init__", init)
    monkeypatch.setattr(errors, "install", lambda: None)
    deleted: list[object] = []
    # the test's application stays
    monkeypatch.setattr(app_module.sip, "delete", deleted.append)
    monkeypatch.delenv(app_module.SCALE_FACTOR, raising=False)
    scales: list[str] = []

    def application(args: list[str]) -> QApplication:
        scales.append(os.environ[app_module.SCALE_FACTOR])
        return qapp

    monkeypatch.setattr(app_module, "QApplication", application)

    def exec_() -> int:
        if len(apps) == 1:
            shell = apps[0].shell
            shell.zoom_to(1.1)
            shell.last_session = Session(apps[0].editor.history, "slots", QRect(0, 0, 100, 100), False, DISCONNECTED)
        return 0

    monkeypatch.setattr(qapp, "exec", exec_)
    monkeypatch.setattr(app_module, "load_window", lambda app, engine: None)

    assert app_module.run_quick(path) == 0
    assert scales == ["1", "1.1"]
    assert sessions[0] is None
    assert sessions[1] is not None
    # each window ends with its QML before its backends (and the application of the first one before the next starts)
    engines = [type(each).__name__ for each in deleted]
    assert engines == [
        "QQmlApplicationEngine",
        "App",
        type(qapp).__name__,
        "QQmlApplicationEngine",
        "App",
    ]


@pytest.mark.parametrize("own", [None, "1.25"])
def test_a_program_the_window_starts_does_not_get_its_zoom(
    monkeypatch: pytest.MonkeyPatch, qapp: QApplication, own: str | None
):
    if own is None:
        monkeypatch.delenv(app_module.SCALE_FACTOR, raising=False)
    else:
        monkeypatch.setenv(app_module.SCALE_FACTOR, own)
    scales: list[str] = []

    def application(args: list[str]) -> QApplication:
        scales.append(os.environ[app_module.SCALE_FACTOR])
        return qapp

    monkeypatch.setattr(app_module, "QApplication", application)

    app_module.start_application(1.5)

    # Qt gets the zoom on top of the user's own factor, what starts after it only the latter
    assert scales == ["1.5" if own is None else "1.875"]
    assert os.environ.get(app_module.SCALE_FACTOR) == own


TWO_APPLICATIONS = """
from PyQt6 import sip
from PyQt6.QtCore import QTimer
from PyQt6.QtQml import QQmlApplicationEngine
from PyQt6.QtQuick import QQuickWindow
from PyQt6.QtWidgets import QApplication
from xtouch_daemon.gui.quick.app import end_application

def opacity_after(duration, ms):
    qapp = QApplication(["test"])
    engine = QQmlApplicationEngine()
    engine.loadData(b"import QtQuick; Window { visible: true; Rectangle { NumberAnimation on opacity"
                    b" { from: 0; to: 1; duration: %d } } }" % duration)
    QTimer.singleShot(ms, qapp.quit)
    qapp.exec()
    window = engine.rootObjects()[0]
    opacity = window.contentItem().childItems()[0].opacity()
    window.close()
    sip.delete(engine)
    end_application(qapp)
    return opacity

assert opacity_after(10000, 100) < 1  # its animation still runs when the window closes
print(opacity_after(50, 400))
"""


def test_the_window_of_a_new_zoom_animates_when_the_last_one_closed_in_an_animation() -> None:
    # applications of their own, as `run_quick` and `run_mixer` start them; Qt's basic render loop shows the problem
    # each time, the threaded one only now and then
    env = os.environ | {"QT_QPA_PLATFORM": "offscreen", "QSG_RENDER_LOOP": "basic"}
    run = subprocess.run([sys.executable, "-c", TWO_APPLICATIONS], env=env, capture_output=True, text=True, timeout=30)
    assert run.stdout.strip() == "1.0", run.stderr


def test_the_trial_goes_to_the_window_of_the_new_zoom(make_ui: MakeUi, ui: Ui):
    shell = ui.app.shell
    process = QProcess()
    process.start("sleep", ["30"])
    assert process.waitForStarted()
    shell.hosting.keep_trying(process)
    shell.zoom_to(1.1)
    session = shell.last_session
    assert session is not None

    after = make_ui(session=session)
    assert after.app.shell.hosting.trying is process

    process.terminate()
    assert process.waitForFinished(5000)
    # only the new window takes the end: the one before would touch what run_quick deletes
    ui.wait_until(lambda: after.app.shell.hosting.trying is None)
    assert after.app.shell.statusText.startswith("The daemon for trying without a device ended (exit code ")
    assert shell.statusText == ""


def test_qt_keeps_the_compiled_qml_in_the_runtime_directory_unless_the_user_chose_a_place() -> None:
    environ = {"XDG_RUNTIME_DIR": "/run/user/1000"}
    cache_qml_in_memory(environ)
    assert environ[QML_CACHE] == "/run/user/1000/xtouch-daemon-gui/qmlcache"

    chosen = {"XDG_RUNTIME_DIR": "/run/user/1000", QML_CACHE: "/srv/qml"}
    cache_qml_in_memory(chosen)
    assert chosen[QML_CACHE] == "/srv/qml"

    nowhere: dict[str, str] = {}
    cache_qml_in_memory(nowhere)
    assert QML_CACHE not in nowhere
