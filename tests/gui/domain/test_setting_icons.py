"""The icons of the settings: every entry of the navigation and every option of its sections has one."""

import pytest
import qtawesome as qta

from xtouch_daemon.gui.domain.schema import SECTIONS, options
from xtouch_daemon.gui.domain.setting_icons import OPTION_ICONS, PAGE_ICONS, option_icon
from xtouch_daemon.gui.quick.pages.settings import SETTINGS_NAV, SETTINGS_PAGES


def test_every_entry_of_the_navigation_has_an_icon():
    assert set(PAGE_ICONS) == set(SETTINGS_NAV)


@pytest.mark.parametrize("section", [name for name in SETTINGS_PAGES if name in SECTIONS])
def test_every_option_of_a_section_of_the_settings_has_an_icon(section: str):
    assert set(OPTION_ICONS[section]) == {option.name for option in options(SECTIONS[section].model)}


def test_the_icons_are_in_the_icon_set(qapp: object):
    names = set(PAGE_ICONS.values()) | {icon for icons in OPTION_ICONS.values() for icon in icons.values()}
    for name in names:
        assert not qta.icon(f"mdi6.{name}").isNull(), name


def test_an_option_of_another_section_has_no_icon():
    assert option_icon("device", "startup") == "power"
    assert option_icon("output", "device") == ""
