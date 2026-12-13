"""
The configuration file: writing the example (`init-config`), checking it and telling what each strip does
(`check-config`), and its JSON Schema for editors (`schema`, also the one of the voice chat bridge).
"""

import dataclasses
import re
import shlex
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Any, assert_never, cast

import click

from xtouch_daemon import __version__
from xtouch_daemon.cli.options import CONFIG_OPTION, JSON_OPTION, echo_json, load_or_fail
from xtouch_daemon.config import presets
from xtouch_daemon.config.audio_strips import AppsStripConfig, AutoStripConfig, DeviceStripConfig
from xtouch_daemon.config.base import ConfigError
from xtouch_daemon.config.bindings import describe_part, fill, placeholders_of
from xtouch_daemon.config.buttons import BUTTON_NAMES, describe_action
from xtouch_daemon.config.files import default_config_path, example_config, load_config
from xtouch_daemon.config.json_schema import schema_text
from xtouch_daemon.config.model import Config
from xtouch_daemon.config.strips import (
    CUSTOM_BUTTONS,
    CustomStripConfig,
    EmptyStripConfig,
    HomeAssistantStripConfig,
    StripConfig,
)
from xtouch_daemon.config.values import MeterPoint, default_encoder
from xtouch_daemon.config.voip_strips import VoipStripConfig
from xtouch_daemon.slots.model import DEFAULT
from xtouch_daemon.slots.outcomes import changes, notes, outcomes, table
from xtouch_daemon.voip.protocol import schema_text as bridge_schema_text


def describe_strip(config: StripConfig, name: str, meter_point: MeterPoint = "pre_fader") -> str:  # noqa: C901  # a dispatch: one case per type of strip
    """
    What the strip of a channel does, for `check-config`; `name` is the channel's (that of its entities),
    `meter_point` where its meter takes the level.
    """
    match config:
        case DeviceStripConfig(choices=choices) if choices:
            titles = [choice.title + _range_text(choice.min_volume, choice.max_volume) for choice in choices]
            either = f"{', '.join(titles[:-1])} or {titles[-1]}" if len(titles) > 1 else titles[0]
            what = f"{config.type}: {either} (Select switches)"
        case DeviceStripConfig(device=()):
            what = f"the default {config.type}"
        case DeviceStripConfig():
            what = f"{config.type} {' or '.join(config.device)}" + (
                ", select makes it the default" if config.button("select").press == "default" else ""
            )
        case AppsStripConfig():
            what = "applications " + presets.describe(config.written("match"), presets.Kind.STREAMS)
        case AutoStripConfig():
            what = "the next application that plays"
        case HomeAssistantStripConfig():
            label = f"{config.label!r} " if config.label else ""
            return f"{label}Home Assistant, entities *.*_{name}_* ({config.color})"
        case CustomStripConfig():
            return _custom_text(config)
        case EmptyStripConfig():
            return "empty"
        case VoipStripConfig():
            label = f"{config.label!r} " if config.label else ""
            who = f"{' or '.join(config.person)} in the voice chat"
            return f"{label}{who}, dark while away ({config.color}, talking: {config.talking_color})"
        case _ as unreachable:
            assert_never(unreachable)
    label = f"{config.label!r} " if isinstance(config, DeviceStripConfig | AppsStripConfig) and config.label else ""
    details = [_color_text(config.color)]
    if config.meter is False:
        details.append("no meter")
    elif config.meter is not True:
        details.append(f"meter: {describe_part(config.meter)}")
    elif meter_point == "post_fader":
        details.append("meter post-fader")
    if config.lcd is not None:
        details.append(f"lcd: {describe_part(config.lcd)}")
    details += _buttons_text(config)
    encoder = config.encoder if config.encoder is not None else default_encoder(config.type, config.fader)
    details.append(f"encoder: {describe_part(encoder)}")
    if config.fader != "volume":
        details.append(f"fader: {describe_part(config.fader)}")
    if (
        not isinstance(config, DeviceStripConfig)
        and config.launch is not None
        and config.button("select").press == "launch"
    ):
        when = "also while it runs" if config.launch_when_running else "while it does not run"
        what += f", select launches {shlex.join(config.launch)} {when}"
    return f"{label}{what} ({', '.join(details)})"


def _buttons_text(config: DeviceStripConfig | AppsStripConfig | AutoStripConfig) -> list[str]:
    """
    What Rec and Solo show (their LED, or the profiles Rec switches), and what the buttons do beyond what the type
    does by default (Select making the device the default or launching is said with what the strip is).
    """
    texts: list[str] = []
    for name in BUTTON_NAMES:
        setup = config.button(name)
        if (
            isinstance(config, DeviceStripConfig)
            and config.profiles
            and setup.press == "profile"
            and setup.led == "press"
        ):
            texts.append(f"{name}: profile {' / '.join(p.label for p in config.profiles)}")
            continue
        acts = [
            f"{part} {describe_action(action)}"
            for part, action in (("press", setup.press), ("hold", setup.hold))
            if action != "off" and not (name == "select" and part == "press" and action in ("default", "launch"))
        ]
        if acts:
            texts.append(f"{name}: {', '.join(acts)}, LED {describe_part(setup.led)}")
        elif name != "select":
            texts.append(f"{name}: {describe_part(setup.led)}")
    return texts


def _color_text(color: object) -> str:
    return color if isinstance(color, str) else f"color: {describe_part(color)}"


def _custom_text(config: CustomStripConfig) -> str:
    """What a custom channel does: what each part is bound to."""
    label = f"{config.label!r} " if config.label else ""
    parts: dict[str, object] = {"fader": config.fader, "encoder": config.encoder, "lcd": config.lcd}
    parts |= {"meter": config.meter, "present": config.present}
    details = [_color_text(config.color)]
    details += [f"{name}: {describe_part(part)}" for name, part in parts.items() if part is not None]
    for name in CUSTOM_BUTTONS:
        setup = config.button(name)
        actions = (("press", setup.press), ("hold", setup.hold))
        acts = [f"{part} {describe_part(action)}" for part, action in actions if action != "off"]
        if acts or setup.led != "off":
            details.append(f"{name}: {', '.join([*acts, f'LED {describe_part(setup.led)}'])}")
    targets = f" for {', '.join(target.name for target in config.targets)}" if config.targets else ""
    together = " together" if config.together else ""
    return f"{label}custom{targets}{together} ({', '.join(details)})"


def describe_targets(config: StripConfig) -> list[str]:
    """
    The programs of each target of a custom channel, with `{target}` filled in (`{value}` stays: a hand gives it),
    for `check-config`: one line per target, none without targets.
    """
    if not isinstance(config, CustomStripConfig):
        return []
    programs = {where: argv for where, argv in config.programs().items() if "target" in placeholders_of(argv)}
    return [
        f"{target.name}: "
        + "; ".join(f"{where} {shlex.join(fill(argv, target=target.value))}" for where, argv in programs.items())
        for target in config.targets
    ]


if TYPE_CHECKING:
    from xtouch_daemon.cli.machine import Finding

ROWS_SHOWN = 12
"""The most rows of the table of outcomes that `check-config` shows without `--all`."""

DIFF_LABELS = 3
"""The most combinations `check-config --diff` names for one change without `--all`."""


@click.command("check-config")
@CONFIG_OPTION
@click.option(
    "--all", "every_row", is_flag=True, help="Show every combination of the table and the diff, however many there are."
)
@click.option(
    "--diff",
    "before_path",
    type=click.Path(path_type=Path, dir_okay=False, exists=True),
    help="Also tell what changes against the configuration in this file, e.g. a copy from before an edit.",
)
@click.option(
    "--live",
    is_flag=True,
    help="Also check the file against this machine: outputs, inputs, cards and profiles, applications that play.",
)
@JSON_OPTION
def check_config(
    config_path: Path | None, every_row: bool, before_path: Path | None, live: bool, as_json: bool
) -> None:
    """Check the configuration and show what each strip does."""
    path = config_path or default_config_path()
    if as_json:
        _check_config_json(config_path, path, before_path, live)
        return
    config = load_or_fail(config_path)
    source = str(path) if path.exists() else "No configuration file, the defaults"
    click.echo(f"{source}: valid")
    setup = config.slots
    if setup.channels:
        click.echo("Channels:")
    for name, strip in setup.channels.items():
        click.echo(f"  {name}: {_describe(config, name, strip)}")
        for line in describe_targets(strip):
            click.echo(f"    {line}")
    click.echo("What the slots show:")
    rows = outcomes(setup.scene)
    # a long table is as hard to read as none: the situations that differ in one thing, the rest on request
    shown = rows
    if len(rows) > ROWS_SHOWN and not every_row:
        shown = [row for row in rows if (row.mode != DEFAULT) + len(row.on) + len(row.flipped) <= 1]
    click.echo(table(shown))
    if len(shown) < len(rows):
        click.echo(f"  ({len(rows) - len(shown)} more combinations of these: check-config --all)")
    if found := notes(setup.scene):
        click.echo("Notes:")
        for note in found:
            click.echo(f"  {note}")
    if before_path is not None:
        _echo_diff(before_path, config, every_row)
    if live:
        click.echo("This machine:")
        for finding in _live(config) or [None]:
            click.echo(f"  {finding.message if finding else 'every output, input, card and profile is there'}")


def _live(config: Config) -> list[Finding]:
    """What `--live` finds: it asks the sound server (imported here, `check-config` alone doesn't need it)."""
    from xtouch_daemon.cli import sound  # the sound server's library only for --live
    from xtouch_daemon.cli.machine import findings

    return findings(config, sound.audio_state(config))


def _describe(config: Config, name: str, strip: StripConfig) -> str:
    meter_point = getattr(strip, "meter_point", None) or config.behavior.meter_point
    return describe_strip(strip, name, meter_point)


def _load_before(before_path: Path) -> Config:
    try:
        return load_config(before_path)
    except ConfigError as e:
        raise click.ClickException(f"--diff: {e}") from e


def _range_text(bottom: int | None, top: int | None) -> str:
    """` (up to 200 %)`, ` (from 20 %)`, ` (20-200 %)` for a choice with a range of its own, else nothing."""
    if bottom is None and top is None:
        return ""
    if bottom is None:
        return f" (up to {top} %)"
    return f" (from {bottom} %)" if top is None else f" ({bottom}-{top} %)"


def channel_changes(before: Config, after: Config) -> dict[str, Any]:
    """
    The channels `after` adds, removes and changes against `before`, and per changed channel the options that
    changed, e.g. `solo.press`, `choices[Phones].max_volume`.
    """
    old = {name: strip.model_dump(mode="json") for name, strip in before.slots.channels.items()}
    new = {name: strip.model_dump(mode="json") for name, strip in after.slots.channels.items()}
    options = {name: changed_options(old[name], new[name]) for name in new if name in old}
    return {
        "added": [name for name in new if name not in old],
        "removed": [name for name in old if name not in new],
        "changed": [name for name, changed in options.items() if changed],
        "options": {name: changed for name, changed in options.items() if changed},
    }


def changed_options(old: object, new: object, path: str = "") -> list[str]:
    """
    Where two values of the file differ, by their path: `solo.press`; an entry of a list of tables by its `label`
    (`choices[Phones].max_volume`), else by its place (`choices[2]`).
    """
    if old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        old_table, new_table = cast("dict[str, object]", old), cast("dict[str, object]", new)
        keys = [*old_table, *(key for key in new_table if key not in old_table)]
        return [
            found
            for key in keys
            for found in changed_options(old_table.get(key), new_table.get(key), f"{path}.{key}" if path else key)
        ]
    if isinstance(old, list) and isinstance(new, list):
        old_rows, new_rows = _rows(cast("list[object]", old)), _rows(cast("list[object]", new))
        if old_rows is not None and new_rows is not None:
            keys = [*old_rows, *(key for key in new_rows if key not in old_rows)]
            return [
                found
                for key in keys
                for found in changed_options(old_rows.get(key), new_rows.get(key), f"{path}[{key}]")
            ]
    return [path]


def _rows(values: list[object]) -> dict[str, object] | None:
    """The tables of a list by their `label` (else by their place, from 1); None for a list of other values."""
    if not all(isinstance(value, dict) for value in values):
        return None
    rows = cast("list[dict[str, object]]", values)
    return {str(row.get("label") or index): row for index, row in enumerate(rows, start=1)}


def _echo_diff(before_path: Path, config: Config, every_row: bool) -> None:
    """
    The channels and the combinations of the table that changed against the file `before_path`: a change that is the
    same in several combinations is one line, with the first of them (all with `--all`).
    """
    before = _load_before(before_path)
    click.echo(f"Changes against {before_path}:")
    channels = channel_changes(before, config)
    grouped: dict[str, list[str]] = {}
    for row in changes(before.slots.scene, config.slots.scene):
        if row.before is None or row.after is None:
            # a mode, state or channel that only one of them has
            shown = row.after or row.before or ()
            what = f"{'new' if row.before is None else 'gone'}, shows {', '.join(shown)}"
        else:
            what = ", ".join(f"slot {n} {row.before[n - 1]} -> {row.after[n - 1]}" for n in row.slots)
        grouped.setdefault(what, []).append(row.label)
    if not any(channels[kind] for kind in ("added", "removed", "changed")) and not grouped:
        click.echo("  none")
    for kind in ("added", "removed"):
        for name in channels[kind]:
            click.echo(f"  channel {name} {kind}")
    for name, changed in channels["options"].items():
        click.echo(f"  channel {name} changed: {', '.join(changed)}")
    for what, labels in grouped.items():
        shown = labels if every_row or len(labels) <= DIFF_LABELS else labels[:DIFF_LABELS]
        more = f" and {len(labels) - len(shown)} more" if len(shown) < len(labels) else ""
        click.echo(f"  {what}: when {'; '.join(shown)}{more}")


def _check_config_json(config_path: Path | None, path: Path, before_path: Path | None, live: bool) -> None:
    """`check-config --json`: every combination; a mistake is `"valid": false` with the error, and exit code 1."""
    file = str(path) if path.exists() or config_path is not None else None
    try:
        config = load_config(config_path)
    except ConfigError as e:
        echo_json({"file": file, "valid": False, "error": str(e)})
        raise SystemExit(1) from e
    channels: dict[str, object] = {}
    for name, strip in config.slots.channels.items():
        channels[name] = {
            "type": strip.type,
            "description": _describe(config, name, strip),
            "targets": describe_targets(strip),
        }
    scene = config.slots.scene
    data: dict[str, object] = {
        "file": file,
        "valid": True,
        "channels": channels,
        "outcomes": outcomes(scene),
        "notes": notes(scene),
    }
    if before_path is not None:
        before = _load_before(before_path)
        data["diff"] = {
            "against": str(before_path),
            "channels": channel_changes(before, config),
            "outcomes": [{**dataclasses.asdict(row), "slots": row.slots} for row in changes(before.slots.scene, scene)],
        }
    if live:
        data["live"] = _live(config)
    echo_json(data)


@click.command("init-config")
@click.argument("path", type=click.Path(path_type=Path, dir_okay=False), required=False)
@click.option("-f", "--force", is_flag=True, help="Overwrite an existing file.")
def init_config(path: Path | None, force: bool) -> None:
    """Write the example configuration (to the default path, or PATH)."""
    path = path or default_config_path()
    if path.exists() and not force:
        raise click.ClickException(f"{path} exists already (--force overwrites it)")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(example_config(), encoding="utf-8")
    click.echo(f"Wrote {path}. Edit it, then check it with: xtouch-daemon check-config")


@click.command("schema")
@click.option("--bridge", is_flag=True, help="The schema of the voice chat bridge instead, for plugins of clients.")
def schema(bridge: bool) -> None:
    """
    Print the JSON Schema of the configuration file. Editors with a TOML language server (Taplo, Tombi) complete
    options from it, show their help and mark mistakes; the example configuration points to the published one.
    """
    click.echo(bridge_schema_text() if bridge else schema_text(), nl=False)


@click.command("agent-guide")
def agent_guide() -> None:
    """
    Print a guide for coding agents (Claude Code, Codex, ...) that edit the configuration for you: the words, the
    commands to run before and after an edit, and the traps. Tell your agent to read it first.
    """
    text = resources.files("xtouch_daemon").joinpath("agent_guide.md").read_text(encoding="utf-8")
    if re.fullmatch(r"\d+\.\d+\.\d+", __version__):
        # the pages of this version: `latest` is a redirect, which an agent's web tool doesn't follow
        text = text.replace("/xtouch-daemon/latest/", f"/xtouch-daemon/{__version__}/")
    click.echo(text, nl=False)


@click.command("presets")
@click.argument("search", required=False)
@JSON_OPTION
def presets_command(search: str | None, as_json: bool) -> None:
    """
    List the presets (`@browsers`, ...) and the parts of names each one stands for, in `match` and `apps` (streams)
    and in `processes`. With SEARCH, only those whose name, description or parts contain it, e.g. `presets spotify`.
    """
    found = [preset for preset in presets.PRESETS.values() if search is None or _preset_has(preset, search)]
    if as_json:
        echo_json(
            {
                "presets": [
                    {
                        "preset": preset.entry,
                        "description": preset.description,
                        "streams": preset.streams,
                        "processes": preset.processes,
                        "note": preset.note or None,
                    }
                    for preset in found
                ]
            }
        )
        return
    if not found:
        raise click.ClickException(
            f'No preset has {search!r}: write a part of the name itself, e.g. match = ["{search}"]'
        )
    for preset in found:
        click.echo(f"{preset.entry}: {preset.description}")
        for kind, names in (("streams", preset.streams), ("processes", preset.processes)):
            if names is not None:
                click.echo(f"    {kind}: {', '.join(names)}")
        if preset.note:
            click.echo(f"    note: {preset.note}")


def _preset_has(preset: presets.Preset, search: str) -> bool:
    """Whether a preset's name, description or a part of a name it stands for contains `search` (any case)."""
    needle = search.lower().removeprefix(presets.PREFIX)
    texts = (preset.name, preset.description, *(preset.streams or ()), *(preset.processes or ()))
    return any(needle in text.lower() or text.lower() in needle for text in texts if text)
