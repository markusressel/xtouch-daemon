"""
What each row of a form shows: its constant parts (`static_of`: title, link, the keys of its suggestions) and its state
(`state_of`: value, placeholder, meaning, problems), from a `RowSpec` and the values in the document. Pure functions;
`Form` puts them into its rows model.
"""

from collections.abc import Mapping
from typing import Any

from xtouch_daemon.config.files import Problem
from xtouch_daemon.gui.domain import mapping, sources
from xtouch_daemon.gui.domain.commands import command_text
from xtouch_daemon.gui.domain.entities import data_text
from xtouch_daemon.gui.domain.schema import Kind, Option, chips_of, describe
from xtouch_daemon.gui.quick.forms import binding, tables
from xtouch_daemon.gui.quick.forms.model import plain, spec_of, table_columns
from xtouch_daemon.gui.quick.forms.row_spec import SEQUENCES, RowSpec, unset_text
from xtouch_daemon.gui.quick.forms.suggestions import NO_SUGGESTIONS, NO_SUGGESTIONS_OF

MATCHED = frozenset({"device", "card", "profile"})
"""The options whose value names something of the sound server, with what it matches under the field."""
TALL = (Kind.TABLES, Kind.BUTTON, Kind.CLAIM, Kind.BINDING, Kind.MAPPING)
"""The kinds that are a list of entries: their name and reset button are at the top, not beside the middle."""


def static_of(spec: RowSpec) -> dict[str, Any]:
    option = spec.option
    static = spec_of(option)
    static.update(
        {
            "titleText": (spec.title or option.title) + ("  *" if option.required else ""),
            "icon": spec.icon,
            "titleTip": option.name + (", required" if option.required else ""),
            "tall": option.kind in TALL,
            "link": spec.link or "",
            "group": spec.group,
            "preview": spec.preview,
            # a sequence shows all strips: too wide to stand beside the options
            "previewSequence": spec.preview in SEQUENCES,
            # the key of the suggestions of the row, and of each column of a table (see `suggestions`)
            "suggestKey": spec.name if spec.suggest is not None or option.presets is not None else "",
            "suggestKeys": {name: f"{spec.name}.{name}" for name in spec.suggest}
            if isinstance(spec.suggest, Mapping)
            else {},
            "matched": option.name in MATCHED and callable(spec.suggest),
            "modes": binding.modes_of(option) if option.kind == Kind.BINDING else [],
            "columnPlaceholders": _column_placeholders(option),
            "nothing": spec.nothing or NO_SUGGESTIONS_OF.get(option.name, NO_SUGGESTIONS),
        }
    )
    return static


def _column_placeholders(option: Option) -> dict[str, str]:
    if option.kind == Kind.BINDING:
        return {
            name: text
            for name, text in binding.COLUMN_PLACEHOLDERS.items()
            if any(column.name == name and not column.required for column in option.columns)
        }
    return dict(tables.TABLE_PLACEHOLDERS) if option.kind == Kind.TABLES else {}


def state_of(spec: RowSpec, value: Any, values: Mapping[str, Any], problems: list[Problem]) -> dict[str, Any]:
    option = spec.option
    shown = option.default if value is None else value
    kind = option.kind
    text, nested = _problems(spec, problems)
    state: dict[str, Any] = {
        "value": plain(value),
        "shown": plain(_shown(spec, kind, value, shown)),
        "set": value is not None,
        "placeholder": _placeholder(spec, value),
        "problems": text,
        "nested": nested,
        "visible": option.shown(values),
        "resettable": spec.resettable and value is not None and not option.required,
        "resetTip": spec.reset_tip or f"Back to the default ({describe(option.default)})",
        "meaning": _meaning(spec, value),
        "matches": _matches(spec, value),
        "helpDefault": option.default_text or (_default_help(spec)),
        "inherited": spec.inherited or "",
        "unsetText": _unset_entry(spec),
    }
    if kind == Kind.BINDING:
        state.update(_binding_state(spec, value))
    return state


def _shown(spec: RowSpec, kind: Kind, value: Any, shown: Any) -> Any:
    option = spec.option
    if kind in (Kind.INTEGER, Kind.NUMBER):
        return shown if isinstance(shown, int | float) and not isinstance(shown, bool) else option.default
    if kind == Kind.SWITCH:
        if value is None and spec.inherited is not None and spec.placeholder:
            return spec.placeholder() == "on"
        return bool(shown)
    if kind == Kind.COLOR:
        if value is None and spec.inherited is not None and spec.placeholder:
            return spec.placeholder()
        return str(shown)
    if kind == Kind.LIST:
        return chips_of(shown)
    if kind == Kind.COMMAND:
        return command_text(shown)
    if kind == Kind.NUMBERS:
        return list(shown) if isinstance(shown, list | tuple) else []
    if kind == Kind.TABLES:
        return [dict(table) for table in shown if isinstance(table, Mapping)] if isinstance(shown, list | tuple) else []
    if kind == Kind.DATA:
        return data_text(value)
    if kind == Kind.MAPPING:
        return mapping.rows_of(shown)
    if kind == Kind.CHOICE:
        return shown if shown in option.choices else None
    return value


def _placeholder(spec: RowSpec, value: object) -> str:
    option = spec.option
    ph = spec.placeholder() if spec.placeholder else None
    match option.kind:
        case Kind.TEXT | Kind.SECRET | Kind.PATH | Kind.ACTION:
            return unset_text(spec.inherited, ph if spec.placeholder else option.default, "")
        case Kind.DATA:
            return unset_text(spec.inherited, ph)
        case Kind.INTEGER | Kind.NUMBER:
            # without a default of its own, what applies depends on something else: the help says what
            return (unset_text(spec.inherited, ph) or "not set") if option.default is None else ""
        case Kind.CHOICE:
            return unset_text(spec.inherited, ph) if spec.placeholder else ""
        case Kind.BINDING:
            return f"default: {binding.default_text(option, spec.placeholder)}" if option.base == Kind.CHOICE else ""
        case Kind.TABLES:
            # what an empty list means, e.g. a `custom` channel without targets
            return (ph or "") if not value else ""
        case _:
            return ""


def _unset_entry(spec: RowSpec) -> str:
    """
    For a choice, the entry that leaves the option out of the file, e.g. `default: dips` (what applies then may change
    with a new version, or comes from elsewhere); for a switch, the word beside it while it is not set. "" for none.
    """
    option = spec.option
    if option.required or option.kind not in (Kind.CHOICE, Kind.SWITCH):
        return ""
    if option.kind == Kind.SWITCH:
        return spec.inherited or "default"
    applies = spec.placeholder() if spec.placeholder else option.default
    return unset_text(spec.inherited, applies) or "not set"


def _default_help(spec: RowSpec) -> str:
    """What a part does unbound, under the help as every default (it may change with other options)."""
    if spec.option.kind == Kind.BINDING and spec.placeholder is not None:
        return spec.placeholder()
    return ""


def _meaning(spec: RowSpec, value: Any) -> str:
    """What the chosen value means; while none is chosen, what the default (the placeholder) means."""
    option = spec.option
    if option.kind == Kind.BINDING:
        chosen = binding.word(option, value, spec.placeholder() if spec.placeholder else None)
        if option.base != Kind.CHOICE and chosen != "homeassistant":
            chosen = None
    elif option.kind == Kind.CHOICE:
        shown = option.default if value is None else value
        chosen = shown if shown in option.choices else None
        if chosen is None and spec.placeholder:
            chosen = spec.placeholder()
    else:
        return ""
    meaning = option.meaning(chosen)
    return f"`{chosen}`: {meaning}" if meaning else ""


def _matches(spec: RowSpec, value: Any) -> dict[str, Any] | None:
    """Under a name: which of the known ones it matches, or that it matches none (None while it is empty)."""
    if spec.option.name not in MATCHED or not callable(spec.suggest) or not isinstance(value, str) or not value:
        return None
    text, found = sources.matches_text(value, spec.suggest())
    return {"text": text, "found": found}


def _binding_state(spec: RowSpec, value: Any) -> dict[str, Any]:
    option = spec.option
    return {
        "mode": binding.mode_of(value),
        "inWords": binding.in_words(option, value),
        "bindTip": binding.bind_tip(option, value),
        "bindTitle": "" if binding.in_words(option, value) else binding.MODE_TITLES[binding.mode_of(value)],
        "channels": spec.channels(),
        # the word the field of the words shows: the value, or the default while it is not bound
        "word": binding.word(option, value, spec.placeholder() if spec.placeholder else None),
        # the watch or the poll, as the column `feed` shows it, and the columns that don't matter now (`every`)
        "feed": binding.feed_of(value, option.columns),
        "hidden": binding.hidden_columns(value),
    }


def _problems(spec: RowSpec, problems: list[Problem]) -> tuple[list[str], dict[str, list[str]]]:
    option = spec.option
    names = spec.names or (spec.name,)

    def below(problem: Problem) -> tuple[int | str, ...]:
        """Where in the option the problem is, e.g. `(2, "label")` of the third table; `()` for it"""
        at = next((name for name in names if name in problem.path), None)
        return () if at is None else problem.path[problem.path.index(at) + 1 :]

    if option.kind == Kind.BINDING:
        by_column, rest = binding.nested(
            [(below(problem), problem.message) for problem in problems],
            {column.name for column in (*option.columns, *table_columns(option))},
        )
        return rest, by_column
    texts: list[str] = []
    for problem in problems:
        rest = below(problem)
        if option.kind != Kind.TABLES or not rest or not isinstance(rest[0], int):
            texts.append(problem.message)
        else:
            texts.append(f"{' '.join([f'{rest[0] + 1}.', *map(str, rest[1:])])}: {problem.message}")
    return texts, {}
