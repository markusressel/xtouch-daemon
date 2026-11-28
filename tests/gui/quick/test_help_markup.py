"""The markup of help is what Qt's styled text knows: it builds no document, rich text builds one per text."""

import re

from xtouch_daemon.gui.domain.tokens import THEMES, ThemeMode
from xtouch_daemon.gui.quick.forms.help import help_html as option_help
from xtouch_daemon.gui.quick.pages.slots_data import rich, rich_lines
from xtouch_daemon.gui.quick.theme import colors_of
from xtouch_daemon.gui.quick.window.rich import help_html

TEXT = "The `fader` of a channel in a state, `[state.gaming]`, a `code & more` and <b>tags</b> of Select."
STYLED_TAGS = {"b", "br", "font", "a", "ul", "ol", "li"}


def tags(markup: str) -> set[str]:
    return set(re.findall(r"</?([a-z]+)", markup))


def test_the_help_of_an_option_uses_only_styled_text():
    markup = option_help(TEXT, "dark", "https://example.org/a?b=1&c=2", "a default")
    assert tags(markup) <= STYLED_TAGS
    assert "DEFAULT" in markup
    assert "a&nbsp;default" in markup
    assert '<a href="https://example.org/a?b=1&amp;c=2">' in markup
    assert "&lt;b&gt;tags&lt;/b&gt;" in markup  # the text is escaped


def test_the_texts_of_the_window_use_only_styled_text():
    markup = help_html(TEXT, colors_of(THEMES[ThemeMode.DARK]))
    assert tags(markup) <= STYLED_TAGS
    assert "<b>Select</b>" in markup


def test_the_texts_of_the_slots_use_only_styled_text():
    assert tags(rich(TEXT)) <= STYLED_TAGS
    assert tags(rich_lines(TEXT + "\nanother line")) <= STYLED_TAGS
    assert '<font color="@state">state</font>' in rich("a state")
