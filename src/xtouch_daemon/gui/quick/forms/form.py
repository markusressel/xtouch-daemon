"""
A form: the rows of the options of one place of the document (a section, a channel, a pool, a state), made from the
models. The form reads the values from the document, puts what a field edits back through the `Editor` (typing in one
option is one step to undo), and says per row what to show: the value, the placeholder, the meaning, the problems.
QML shows it (`FormView` of `XTouch.Forms`): a row per option, its field by the kind of the option.

A form keeps its rows (`FormRowsModel`) by the names of the options. A new value changes the `state` of its row in
place; the rows, the fields and their columns are not made anew. Loading values never writes them back.

For a page: `Form(forms_of(app), [RowSpec(option), ...], base=("behavior",))`, or the rows of a strip type with
`strip_rows`. A form for another place of the document (another channel of the same type) is `form.retarget(base)`.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Any, cast

from pydantic import ValidationError
from PyQt6.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot  # pyright: ignore[reportUnknownVariableType]
from PyQt6.QtGui import QFontMetricsF, QGuiApplication

from xtouch_daemon.config.files import Problem
from xtouch_daemon.config.sections import BehaviorConfig, DeviceConfig
from xtouch_daemon.gui.domain import sources
from xtouch_daemon.gui.domain.changes import Change, Scope
from xtouch_daemon.gui.domain.demos import Part, Strip, scene
from xtouch_daemon.gui.domain.entities import attribute_suggestions
from xtouch_daemon.gui.domain.schema import Kind, Option
from xtouch_daemon.gui.domain.slots_document import OptionPath
from xtouch_daemon.gui.domain.sources import Suggestion, preset_suggestions, preset_tip
from xtouch_daemon.gui.domain.tokens import IconSize, Space
from xtouch_daemon.gui.quick.device.part import CAPTION_WIDTH, PartPreviewModel
from xtouch_daemon.gui.quick.device.sequence import SequencePreviewModel
from xtouch_daemon.gui.quick.forms import binding, entity_table, suggestions, tables
from xtouch_daemon.gui.quick.forms.buttons import ButtonLogic
from xtouch_daemon.gui.quick.forms.context import FormContext
from xtouch_daemon.gui.quick.forms.help import colors_of
from xtouch_daemon.gui.quick.forms.model import FormRowsModel, plain
from xtouch_daemon.gui.quick.forms.row_spec import SEQUENCES, RowSpec
from xtouch_daemon.gui.quick.forms.row_state import state_of, static_of
from xtouch_daemon.gui.quick.forms.suggestions import NO_SUGGESTIONS, NO_SUGGESTIONS_OF, Suggest

ICON_ROOM = IconSize.MEDIUM + Space.S
"""What the icon before the name of a row takes of the column of names, with its gap (see `OptionRow.qml`)."""
LABEL_WIDTH = 144
"""The width of the column of names of a form."""
WIDEST_TITLE = LABEL_WIDTH + 2 * 16
"""The widest column of names `title_width` makes: a longer name wraps."""


class Form(QObject):
    """See the module."""

    changed = pyqtSignal(arguments=[])
    """The rows were shown again after a change of the document."""
    restChanged = pyqtSignal(arguments=[])
    titleWidthChanged = pyqtSignal(arguments=[])
    activeChanged = pyqtSignal(arguments=[])
    edited = pyqtSignal(str, arguments=["name"])
    """A field of the row `name` changed the document."""

    def __init__(
        self,
        context: FormContext,
        specs: Sequence[RowSpec] = (),
        base: OptionPath = (),
        present: Callable[[], bool] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent or context)  # pyright: ignore[reportArgumentType]
        self.context = context
        self.editor = context.editor
        self.base = base
        self.present = present
        """Whether the place is in the document; rows read nothing (they show defaults) while it is not."""
        self._model = FormRowsModel(self)
        self._specs: dict[str, RowSpec] = {}
        self._rest: list[str] = []
        self._resolved: dict[str, Any] = {}
        self.strip = ""
        """The strip type the form is for (what the previews of its groups show)."""
        self._previews: dict[str, PartPreviewModel | SequencePreviewModel] = {}
        self._title_width = 0
        self._active = True
        self._dirty = False
        self._reveal = ""
        self.least = 0
        """The longest name of rows shown with this form's, so the column of names is as wide as theirs."""
        self.editor.changed.connect(self._changed)
        context.audioChanged.connect(self._audio_changed)
        context.entitiesChanged.connect(self._audio_changed)
        self.set_specs(specs)

    # -- what QML reads ---------------------------------------------------------------------------------------------

    @pyqtProperty(QObject, constant=True)
    def rows(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        return self._model

    @pyqtProperty(QObject, constant=True)
    def tools(self) -> QObject:  # pyright: ignore[reportRedeclaration]
        """The helpers every form shares (`FormContext`): the help as rich text, the file dialog, lists of tables."""
        return self.context

    @pyqtProperty("QStringList", notify=restChanged)
    def rest(self) -> list[str]:  # pyright: ignore[reportRedeclaration]
        """The problems of the place that belong to no row (the whole section, an unknown option)."""
        return self._rest

    @pyqtProperty(int, notify=titleWidthChanged)
    def titleWidth(self) -> int:  # pyright: ignore[reportRedeclaration]
        """The width of the column of names: the longest name of the rows shown, up to `WIDEST_TITLE`."""
        return self._title_width

    resolvedChanged = pyqtSignal(arguments=[])

    @pyqtProperty("QVariantMap", notify=resolvedChanged)
    def resolved(self) -> dict[str, Any]:  # pyright: ignore[reportRedeclaration]
        """The value of every option as it counts (unset ones as their defaults): what a preview of a part shows."""
        return self._resolved

    @pyqtProperty(int, constant=True)
    def previewWidth(self) -> int:  # pyright: ignore[reportRedeclaration]
        """The width of the preview of a part, in pixels at 100 %: the options of its group make room for it."""
        return CAPTION_WIDTH

    @pyqtProperty(bool, notify=activeChanged)
    def active(self) -> bool:  # pyright: ignore[reportRedeclaration]
        return self._active

    @active.setter
    def active(self, active: bool) -> None:
        if active != self._active:
            self._active = active
            self.activeChanged.emit()
            if active and self._dirty:
                self.refresh()

    # -- the rows ---------------------------------------------------------------------------------------------------

    def set_specs(self, specs: Sequence[RowSpec]) -> None:
        """The rows of the form (by the names of their options); the ones that stay change in place."""
        self._specs = {spec.name: spec for spec in specs}
        self._statics = {spec.name: static_of(spec) for spec in specs}
        group = ""
        for index, spec in enumerate(specs):
            static = self._statics[spec.name]
            # a heading where a group starts, a line between the rows of a group (a row shown with another sits
            # under it)
            static["groupStart"] = spec.group != group
            static["divided"] = index > 0 and spec.group == group and spec.option.shown_with is None
            group = spec.group
        # the last row of its group
        for index, spec in enumerate(specs):
            after = specs[index + 1] if index + 1 < len(specs) else None
            self._statics[spec.name]["groupEnd"] = after is None or after.group != spec.group
        self.refresh()

    def retarget(self, base: OptionPath) -> None:
        """The same rows for another place of the document (another channel of the type); the values are its own."""
        self.base = base
        self.refresh()

    def path_of(self, spec: RowSpec, name: str | None = None) -> OptionPath:
        return spec.path if spec.path is not None and name is None else (*self.base, name or spec.name)

    def _read(self, spec: RowSpec) -> Any:
        if spec.get is not None:
            return spec.get()
        if self.present is not None and not self.present():
            return None
        return self.editor.document.get(self.path_of(spec))

    def _values(self) -> dict[str, Any]:
        """The values of the options by name, an unset one as its default (see `Option.shown`)."""
        values: dict[str, Any] = {}
        for name, spec in self._specs.items():
            value = self._read(spec)
            values[name] = spec.option.default if value is None else value
        return values

    def refresh(self) -> None:
        """Shows the document again: the rows keep their fields, their states change in place."""
        if not self._active:
            self._dirty = True
            return
        self._dirty = False
        values = self._values()
        validation = self.editor.validation
        rows: list[tuple[str, Mapping[str, Any], Mapping[str, Any]]] = []
        claimed: set[tuple[Any, ...]] = set()
        for name, spec in self._specs.items():
            problems: list[Problem] = []
            for each in spec.names or (name,):
                path = self.path_of(spec, each)
                claimed.add(path)
                problems.extend(validation.at(*path))
            rows.append((name, self._statics[name], self.row_state(spec, values, problems)))
        self._model.show(_divide(rows))
        resolved = plain(values)
        if resolved != self._resolved:
            self._resolved = resolved
            self.resolvedChanged.emit()
        self._show_rest(claimed, validation)
        self._show_title_width()
        self._play_previews()
        self.changed.emit()

    @pyqtSlot(str, result=QObject)  # pyright: ignore[reportArgumentType]
    def previewModel(self, part: str) -> QObject:
        """
        The model of the preview of a part (`encoder`, `display`, ...), or of a sequence (`startup`, `shutdown`): it
        plays what the values do.
        """
        if not part:
            # a preview that is not told its part yet: one of its own, so it takes no hook of a later one
            return PartPreviewModel("display", self)
        found = self._previews.get(part)
        if found is None:
            if part in SEQUENCES:
                found = SequencePreviewModel(part == "startup", self)
            else:
                found = PartPreviewModel(cast(Part, part), self)
            self._previews[part] = found
            self._play(part, found)
        return found

    def _play_previews(self) -> None:
        for part, model in self._previews.items():
            self._play(part, model)

    def _play(self, part: str, model: PartPreviewModel | SequencePreviewModel) -> None:
        if isinstance(model, SequencePreviewModel):
            try:
                device = DeviceConfig.model_validate(self._resolved)
            except ValidationError:
                return  # a value that is wrong: the row says so, the preview plays what it played
            model.play(device.pace(model.startup))
            return
        config = self.editor.validation.config
        behavior = config.behavior if config else BehaviorConfig()
        model.play(scene(cast(Part, part), Strip(self.strip, self._resolved, behavior)))

    def row_state(self, spec: RowSpec, values: Mapping[str, Any], problems: list[Problem]) -> dict[str, Any]:
        """What the row of `spec` shows now (see `row_state.state_of`); a form for a page adjusts it."""
        return state_of(spec, self._read(spec), values, problems)

    def _show_rest(self, claimed: set[tuple[Any, ...]], validation: Any) -> None:
        """The problems of the place that no row shows: its whole (`[device]`) or an option the model doesn't know."""
        if not self.base:
            rest: list[str] = []
        else:
            rest = [
                problem.message if len(problem.path) == len(self.base) else str(problem)
                for problem in validation.at(*self.base)
                if not any(problem.path[: len(path)] == path for path in claimed)
            ]
        if rest != self._rest:
            self._rest = rest
            self.restChanged.emit()

    def _show_title_width(self) -> None:
        metrics = QFontMetricsF(QGuiApplication.font())
        width = max(
            (
                int(metrics.horizontalAdvance(static["titleText"])) + 2 + (ICON_ROOM if static["icon"] else 0)
                for static in self._statics.values()
            ),
            default=0,
        )
        width = max(min(WIDEST_TITLE, width), min(WIDEST_TITLE, self.least))
        if width != self._title_width:
            self._title_width = width
            self.titleWidthChanged.emit()

    def _changed(self, change: Change) -> None:
        if change.scope is not Scope.FILE:
            self.refresh()

    def _audio_changed(self) -> None:
        self.refresh()

    # -- editing ----------------------------------------------------------------------------------------------------

    def coerce(self, option: Option, value: Any) -> Any:
        """The value of a field for the file: empty is none (the default applies), numbers of the kind."""
        if value in ("", []):
            return None
        if option.kind == Kind.INTEGER and isinstance(value, int | float):
            return int(value)
        if option.kind == Kind.NUMBER and isinstance(value, int | float) and not isinstance(value, bool):
            return float(value)
        if option.kind == Kind.COMMAND and isinstance(value, str):
            # a line of spaces is no command
            return value.strip() or None
        if option.kind == Kind.LIST and isinstance(value, list):
            return [str(item) for item in value]  # pyright: ignore[reportUnknownVariableType]
        return value

    def _write(self, spec: RowSpec, value: Any) -> None:
        if spec.put is not None:
            spec.put(value)
        elif value is None:
            self.editor.document.unset(self.path_of(spec))
        else:
            self.editor.document.set(self.path_of(spec), value)

    @pyqtSlot(str, "QVariant")
    def setValue(self, name: str, value: Any) -> None:
        """A field edited the option `name`: into the document, as one step to undo (typing in it merges)."""
        spec = self._specs.get(name)
        if spec is None:
            return
        value = self.coerce(spec.option, value)
        if self._read(spec) == value and (value is not None or self._read(spec) is None):
            return
        self._write(spec, value)
        self.editor.edited(Change(Scope.VALUE, self.path_of(spec)))
        self.edited.emit(name)

    @pyqtSlot(str)
    def reset(self, name: str) -> None:
        """Back to the default: the option is removed."""
        spec = self._specs.get(name)
        if spec is None:
            return
        self._write(spec, None)
        self.editor.edited(Change(Scope.VALUE, self.path_of(spec)))
        self.edited.emit(name)

    revealRequested = pyqtSignal(str, arguments=["name"])

    @pyqtSlot(str)
    def reveal(self, name: str) -> None:
        """
        Asks the view to show the row of an option and give it the focus. A view that is still being built (or not
        made yet) takes the request when it is ready (`takeReveal`).
        """
        if name in self._specs:
            self._reveal = name
            self.revealRequested.emit(name)

    @pyqtSlot(result=str)  # pyright: ignore[reportArgumentType]
    def takeReveal(self) -> str:
        """The option a `reveal` asked for that no view has shown yet (empty without one); the request is done."""
        name, self._reveal = self._reveal, ""
        return name

    # -- suggestions ------------------------------------------------------------------------------------------------

    def _suggester(self, key: str, line: Mapping[str, Any]) -> tuple[Callable[[], tuple[Suggestion, ...]], str, bool]:
        """What a field suggests: the lines, what it says without any, whether they have icons."""
        if key == "@entity":
            source = self.context.entity_source
            return (
                lambda: source.suggestions(),
                (source.why() or "None known").replace("`", ""),
                True,
            )
        if key == "@attribute":
            source = self.context.entity_source
            entity = source.entity(line.get("entity"))
            if not line.get("entity"):
                nothing = "Pick the entity first"
            elif why := source.why():
                nothing = why
            else:
                nothing = "Home Assistant tells no attributes of it" if entity is not None else "The entity is unknown"
            return (lambda: attribute_suggestions(entity), nothing.replace("`", ""), False)
        name, _, column = key.partition(".")
        spec = self._specs.get(name)
        if spec is None:
            return (lambda: (), NO_SUGGESTIONS, False)
        nothing = spec.nothing or NO_SUGGESTIONS_OF.get(name, NO_SUGGESTIONS)
        return (self._column_suggest(spec, column, line), nothing, False)

    @staticmethod
    def _column_suggest(spec: RowSpec, column: str, line: Mapping[str, Any]) -> Suggest:
        """The suggestions of an option, or of a column of a table (the presets of a list first)."""
        suggest = spec.suggest
        found: Suggest | None
        if isinstance(suggest, Mapping):
            fn = suggest.get(column)
            found = (lambda: fn(dict(line))) if fn is not None else None
        else:
            found = suggest
        presets = spec.option.presets
        if presets is None or column:
            return found or (lambda: ())

        def with_presets() -> tuple[Suggestion, ...]:
            return preset_suggestions(presets) + (found() if found is not None else ())

        return with_presets

    @pyqtSlot(str, "QVariantMap", str, str, result="QVariantMap")
    def suggestions(self, key: str, line: dict[str, Any], text: str, mode: str) -> dict[str, Any]:
        """
        The lines of the list under a field for what is typed. `key` is the option (`device`), the column of a table
        (`choices.profile`; `line` has the other values of the entry), `@entity` or `@attribute`.
        """
        suggest, nothing, icons = self._suggester(key, line)
        found = sources.filtered(text, suggest())
        return suggestions.lines(found, text, colors_of(mode), nothing, icons)

    @pyqtSlot(str, "QVariantMap", str, result="QVariantMap")
    def picked(self, key: str, line: dict[str, Any], value: str) -> dict[str, Any]:
        """What else a pick sets: a device only in another profile of its card gives that card and profile."""
        suggest, _, _ = self._suggester(key, line)
        found = next((s for s in suggest() if s.value == value), None)
        if found is None or found.card is None:
            return {}
        return {"card": found.card, "profile": found.profile or ""}

    @pyqtSlot(str, "QVariantMap", str)
    def forget(self, key: str, line: dict[str, Any], value: str) -> None:
        """Forgets a device the daemon remembers (Delete in the list)."""
        suggest, _, _ = self._suggester(key, line)
        found = next((s for s in suggest() if s.value == value), None)
        if found is not None and found.forget is not None:
            found.forget()

    @pyqtSlot(str, str, result="QString")
    def presetTip(self, name: str, value: str) -> str:
        """What a preset in a list says of itself ("Web browsers: firefox, ..."), "" for a name."""
        spec = self._specs.get(name)
        presets = spec.option.presets if spec is not None else None
        return preset_tip(value, presets) if presets is not None else ""

    @pyqtSlot(str, "QVariantMap", result="QVariantMap")
    def entrySummary(self, name: str, entry: dict[str, Any]) -> dict[str, Any]:
        """What an entry of a list of tables says of itself: a title and lines."""
        spec = self._specs.get(name)
        suggest = spec.suggest if spec is not None else None

        def describe_value(column: str, value: object) -> str:
            fn = suggest.get(column) if isinstance(suggest, Mapping) else None
            if fn is None:
                return ""
            found = next((s for s in fn(dict(entry)) if s.value == value), None)
            return tables.trim(found.detail) if found is not None and found.detail else ""

        title, lines = tables.summary(entry, describe_value)
        return {"title": title, "lines": lines}

    # -- buttons ----------------------------------------------------------------------------------------------------

    def _buttons(self, name: str) -> ButtonLogic | None:
        spec = self._specs.get(name)
        return spec.buttons if spec is not None else None

    @pyqtSlot(str, "QVariant", result="QVariantMap")
    def buttonLoad(self, name: str, value: Any) -> dict[str, Any]:
        """The texts of the parts of a button for its value in the file, and the tables kept for the programs."""
        logic = self._buttons(name)
        if logic is None:
            return {"texts": {}, "kept": {}}
        texts, kept = logic.load(value)
        return {"texts": texts, "kept": kept}

    @pyqtSlot(str, "QVariantMap", "QVariantMap", result="QVariantMap")
    def buttonView(self, name: str, texts: dict[str, str], kept: dict[str, Any]) -> dict[str, Any]:
        logic = self._buttons(name)
        return plain(logic.view(texts, kept)) if logic is not None else {"parts": [], "meaning": ""}

    @pyqtSlot(str, "QVariantMap", "QVariantMap", result="QVariantMap")
    def buttonEdit(self, name: str, texts: dict[str, str], kept: dict[str, Any]) -> dict[str, Any]:
        """The value for the texts, and the tables the parts are now (what is in the list is what the parts are)."""
        logic = self._buttons(name)
        if logic is None:
            return {"value": None, "kept": {}}
        value = logic.value(texts, kept)
        return {"value": plain(value), "kept": logic.kept_of(value), "isNone": value is None}

    # -- bindings and tables of entities ----------------------------------------------------------------------------

    @pyqtSlot(str, str, "QVariantMap", result="QVariant")
    def bindValue(self, name: str, mode: str, kept: dict[str, Any]) -> Any:
        """The value for binding the part to `mode` (see `binding.bound_value`)."""
        spec = self._specs.get(name)
        return plain(binding.bound_value(mode, kept, spec.channels() if spec is not None else []))

    @pyqtSlot("QVariantMap", str, "QVariant", result="QVariantMap")
    def bindKept(self, kept: dict[str, Any], mode: str, table: Any) -> dict[str, Any]:
        """The options a part had in each mode, after it is bound to `mode` with `table` (see `binding.remember`)."""
        return binding.remember(kept, mode, table if isinstance(table, dict) else {})

    @pyqtSlot(str, "QVariantMap", "QVariantMap", "QVariant", result="bool")
    def buttonShows(self, name: str, texts: dict[str, str], kept: dict[str, Any], value: Any) -> bool:
        """Whether the texts of a button are what its value in the file makes: they stay as they were typed."""
        logic = self._buttons(name)
        return logic is not None and plain(logic.value(texts, kept)) == plain(value)

    @pyqtSlot(str, "QVariantMap", result="double")
    def programStart(self, name: str, table: dict[str, Any]) -> float:
        return binding.number_start(name, table)

    @pyqtSlot(str, "QVariant", str, bool, "QVariantMap", result="QString")
    def entityPlaceholder(self, name: str, default: Any, marker: str, sets: bool, table: dict[str, Any]) -> str:
        entity = self.context.entity_source.entity(table.get("entity"))
        return entity_table.placeholder(name, default, marker, sets, table, entity) or ""

    @pyqtSlot(str, bool, "QVariantMap", result="double")
    def entityStart(self, name: str, sets: bool, table: dict[str, Any]) -> float:
        entity = self.context.entity_source.entity(table.get("entity"))
        return entity_table.start_of(name, table, sets, entity)


def _divide(rows: list[tuple[str, Mapping[str, Any], Mapping[str, Any]]]) -> list[tuple[str, Mapping[str, Any], Any]]:
    """
    The rows with `divided` in their state: a line above a row only under a row of its group that shows (one that is
    hidden, e.g. a source a state doesn't have, leaves no line at the top).
    """
    divided: list[tuple[str, Mapping[str, Any], Any]] = []
    above = False
    for name, static, info in rows:
        if static["groupStart"]:
            above = False
        divided.append((name, static, {**info, "divided": static["divided"] and above}))
        if info.get("visible") is not False:
            above = True
    return divided
