"""How many items a form builds: the form of `output` has about 90 options, and most of their details never show."""

from PyQt6.QtQuick import QQuickItem

from tests.gui.quick.test_channels import page
from tests.support.quick import Ui

# the form of `output` made 4,700 items when every detail and reset button was built at once; it makes about 1,000 now
FORM_OUTPUT_ITEMS = 1500


def count(item: QQuickItem) -> int:
    """The items under `item`, itself included."""
    return 1 + sum(count(child) for child in item.childItems())


def test_the_form_of_output_builds_only_what_shows(ui: Ui):
    page(ui)
    assert count(ui.item("form_output")) < FORM_OUTPUT_ITEMS
