"""
The base of the models of the configuration, its error, and the metadata of choices for the GUI.
"""

import difflib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
)


class Model(BaseModel):
    # a typo in an option name is an error, not silently ignored; the docstrings of the fields are their descriptions,
    # which the GUI shows as help
    model_config = ConfigDict(extra="forbid", frozen=True, use_attribute_docstrings=True)


@dataclass(frozen=True, eq=False)
class Meanings:
    """
    What the values of a choice mean, as metadata of its option (`Annotated[Indicator, INDICATORS]`): the GUI shows
    the meaning of the chosen value. Keep it in line with the tables of the docs.
    """

    meanings: Mapping[str, str]


@dataclass(frozen=True)
class ShownWith:
    """
    An option that matters only while another option of its section has a value, as metadata of it
    (`Annotated[int, ShownWith("startup", "sweep")]`): the GUI shows it only then.
    """

    option: str
    value: str


@dataclass(frozen=True)
class Placeholders:
    """
    The placeholders a command may use (`value`, `target`), as metadata of it (`Annotated[Command, Placeholders(
    "value")]`): the GUI offers them in the field of the command and underlines others.
    """

    names: tuple[str, ...]


class ConfigError(Exception):
    """A configuration that can't be used, with a message for the user."""


def error_path(loc: Sequence[int | str]) -> tuple[int | str, ...]:
    """
    The place of a pydantic error as in the file: without the tags of the unions of words and tables (`~text`,
    `~table`, see `bindings.text_or_table()`), which say what kind of value it is, not where.
    """
    return tuple(part for part in loc if not str(part).startswith("~"))


def error_place(loc: Sequence[int | str]) -> str:
    """The place of a pydantic error as in the file, e.g. `fader.set` (see `error_path()`)."""
    return ".".join(str(part) for part in error_path(loc))


def error_message(error: Any) -> str:
    """The message of a pydantic error, without the "Value error, " pydantic puts before those of validators."""
    return str(error["msg"]).removeprefix("Value error, ")


def known_options() -> frozenset[str]:
    """The names of the options of every model of the configuration (and their aliases): for hints on typos."""
    names: set[str] = set()
    pending = [Model]
    while pending:
        model = pending.pop()
        pending.extend(model.__subclasses__())
        for name, field in model.model_fields.items():
            names.add(name)
            if field.alias:
                names.add(field.alias)
    return frozenset(names)


def binding_options() -> frozenset[str]:
    """The options of the bindings (`set`, `watch`, `run`, ...): where else they are, they belong in a binding."""
    from xtouch_daemon.config.bindings import (  # (here: bindings import this module)
        LevelBinding,
        RunAction,
        ValueBinding,
    )

    return frozenset(name for model in (ValueBinding, LevelBinding, RunAction) for name in model.model_fields)


_LABEL_REQUIRED = re.compile(r"(?:^|[ .])label: Field required$")


def hinted(line: str) -> str:
    """A line of the errors of a file with the hint a typo or a missing option calls for."""
    suffix = ": Extra inputs are not permitted"
    if line.endswith(suffix):
        name = line[: -len(suffix)].rsplit(" ", 1)[-1].rsplit(".", 1)[-1]
        if name in binding_options():
            return f"{line} (an option of a binding, e.g. fader = {{ set = ... }})"
        # (an option that is known somewhere else is no typo of itself)
        close = difflib.get_close_matches(name, sorted(known_options() - {name}), n=1, cutoff=0.8)
        return f"{line} (did you mean {close[0]}?)" if close else line
    if _LABEL_REQUIRED.search(line):
        return f"{line} (the name of the strip on the LCD, up to 7 characters)"
    return line
