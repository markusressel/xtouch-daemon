"""Bindings: a part bound to Home Assistant, an entity, a program of your own or a custom channel."""

from typing import Any

from tests.gui.quick.test_forms import out, rows  # noqa: F401  (the fixture)
from xtouch_daemon.gui.domain.places import HOME_ASSISTANT
from xtouch_daemon.gui.quick.forms import binding
from xtouch_daemon.gui.quick.forms.form import Form


def spec(form: Form, name: str) -> dict[str, Any]:
    return rows(form)[name]["spec"]


def test_a_value_says_how_it_is_bound():
    assert binding.mode_of(None) == binding.WORDS
    assert binding.mode_of(False) == binding.WORDS
    assert binding.mode_of(HOME_ASSISTANT) == binding.HOME_ASSISTANT
    assert binding.mode_of({"entity": "light.desk"}) == binding.ENTITY
    assert binding.mode_of({"channel": "x"}) == binding.CHANNEL
    assert binding.mode_of({"launch": ["a"]}) == binding.PROGRAM


def test_binding_to_a_mode_keeps_what_the_mode_had(out: Form):  # noqa: F811
    assert out.bindValue("color", binding.CHANNEL, {}) == {"channel": ""}
    assert out.bindValue("color", binding.WORDS, {}) is None
    assert out.bindValue("color", binding.HOME_ASSISTANT, {}) == HOME_ASSISTANT
    assert out.bindValue("color", binding.PROGRAM, {binding.PROGRAM: {"watch": ["a"]}}) == {"watch": ["a"]}
    assert out.bindValue("color", binding.ENTITY, {}) == {"entity": ""}
    assert out.bindValue("color", binding.ENTITY, {binding.ENTITY: {"entity": "light.a"}}) == {"entity": "light.a"}


def test_problems_inside_a_binding_go_to_its_option():
    by_column, rest = binding.nested(
        [(("fader", "max"), "too high"), ((), "service: nothing sets it"), ((), "other")], {"fader", "service"}
    )
    assert by_column["fader"] == ["too high"]
    assert by_column["service"] == ["Nothing sets it"]
    assert rest == ["other"]
