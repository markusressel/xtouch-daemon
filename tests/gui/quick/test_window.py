"""The window in Qt Quick: its rail shows the pages, the theme changes in place."""

from PyQt6.QtGui import QColor

from tests.support.quick import Ui
from xtouch_daemon.gui.domain.tokens import THEMES, ThemeMode
from xtouch_daemon.gui.quick.engine import theme_of


def test_a_new_theme_changes_the_window_in_place(ui: Ui):
    theme_of(ui.engine).setMode(ThemeMode.LIGHT.value)
    ui.settle()
    assert ui.window.property("color") == QColor(THEMES[ThemeMode.LIGHT].surface)
