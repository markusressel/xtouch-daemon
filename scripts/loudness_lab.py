"""
The loudness lab: plays an audio file through the real loudness filter of the daemon (`audio.loudness`), in several
variants at once, records what comes out and compares it with what went in. A tool for choosing the defaults of the
profiles (`config.loudness`), never run in CI: it needs PipeWire, `pactl`, `pw-cat`, `pw-record`, ffmpeg and the LV2
plugins of LSP. See docs/development/loudness-lab.md.

    uv run python scripts/loudness_lab.py film.wav --auto --variant movies --variant night
    uv run python scripts/loudness_lab.py film.wav --at 12:30 --len 20 --variant night:compress_ratio=6

Each variant gets its own temporary null sink and its own `pipewire` with the filter; nothing plays on a sound device,
and the default output stays as it is. At the end (also after an error or Ctrl+C) the filters end and the null sinks
are unloaded.
"""

import argparse
import json
import math
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, get_args

from xtouch_daemon.audio.loudness import controls, filter_config
from xtouch_daemon.config.loudness import LoudnessConfig, LoudnessProfileConfig, Profile

STEP = 0.1
"""Seconds between two values of the momentary loudness (ffmpeg's `ebur128`)."""
FLOOR = -70.0
"""LUFS below which a value counts as silence, as in EBU R 128."""
DIALOG_BAND = 3.0
"""LU around the median of the input within which a value counts as dialog."""
LOUDEST = 0.03
"""The share of the loudest values: the screams and bangs."""
QUIET_BELOW = 10.0
"""LU under the dialog below which (and above `FLOOR`) a value counts as quiet: rumble, wind, a room."""
QUIET_GAP = 1.0
"""Seconds of louder sound a quiet stretch may have within it, e.g. a step."""
NAME = "xtouch_lab"
"""The start of the node names of the lab: the daemon doesn't know them, so it leaves them alone."""
LINK_GROUP = "filter-chain-xtouch-lab"
"""
The `node.link-group` of the player and the recorder: a running daemon hides streams of filter chains, so they show on
no strip.
"""
NO_RESTORE = {"state.restore-props": False, "state.restore-target": False}
"""WirePlumber neither restores a volume for the streams of the lab nor remembers theirs."""


# -- analysis (pure) ------------------------------------------------------------------------------------------------

_MOMENTARY = re.compile(r"\bt:\s*([0-9.]+)\s.*?\bM:\s*(-?[0-9.]+|-inf|nan)")


def parse_momentary(log: str) -> list[float]:
    """The momentary loudness, in LUFS, every `STEP`, from the log of ffmpeg's `ebur128=framelog=verbose`."""
    values: list[float] = []
    for line in log.splitlines():
        match = _MOMENTARY.search(line)
        if match is not None:
            value = float(match.group(2))
            values.append(value if math.isfinite(value) else -math.inf)
    return values


def audible(values: Sequence[float]) -> list[float]:
    return [value for value in values if value > FLOOR]


def dialog_level(values: Sequence[float]) -> float:
    """The median of the values that are no silence: most of a film is dialog."""
    return statistics.median(audible(values))


def align(reference: Sequence[float], recording: Sequence[float], max_lag: int) -> int:
    """
    By how many values the recording is later than the reference (0 to `max_lag`): the lag at which the two series
    correlate best. The recording starts before the playback, so it is never earlier.
    """

    def score(lag: int) -> float:
        pairs = [(max(a, FLOOR), max(b, FLOOR)) for a, b in zip(reference, recording[lag:], strict=False) if a > FLOOR]
        if len(pairs) < 10:
            return -math.inf
        xs, ys = zip(*pairs, strict=True)
        try:
            return statistics.correlation(xs, ys)
        except statistics.StatisticsError:
            return -math.inf

    return max(range(max_lag + 1), key=score)


def quiet_stretch(values: Sequence[float], dialog: float) -> tuple[int, int] | None:
    """The longest stretch (start, end) of quiet values (`QUIET_BELOW`), with gaps of `QUIET_GAP`; None without."""
    gap = round(QUIET_GAP / STEP)
    best: tuple[int, int] | None = None
    start: int | None = None
    last = -gap - 1
    for index, value in enumerate(values):
        if FLOOR < value < dialog - QUIET_BELOW:
            if start is None or index - last > gap:
                start = index
            last = index
            if best is None or last + 1 - start > best[1] - best[0]:
                best = (start, last + 1)
    return best


def loudest(values: Sequence[float], dialog: float) -> float:
    """LU the loudest values (`LOUDEST`) stand over the dialog, on average."""
    ordered = sorted(audible(values), reverse=True)
    top = ordered[: max(1, round(len(ordered) * LOUDEST))]
    return statistics.fmean(top) - dialog


@dataclass(frozen=True)
class Stats:
    dialog: float
    """LUFS of the dialog: the median at the moments the input is within `DIALOG_BAND` of its median."""
    loudest: float
    """LU the loudest 3 % stand over the dialog."""
    peak: float
    """LU the loudest moment stands over the dialog."""
    quiet: float | None
    """LU the longest quiet stretch stands under (negative) the dialog, by its median; None without one."""
    quiet_end: float | None
    """The same over the last third of the stretch, where a slow lift has come up."""


def stats(reference: Sequence[float], values: Sequence[float]) -> Stats:
    """The stats of a series aligned to the reference (the input; `values` of the input itself for its own)."""
    length = min(len(reference), len(values))
    reference, values = reference[:length], values[:length]
    middle = dialog_level(reference)
    at_dialog = [b for a, b in zip(reference, values, strict=True) if abs(a - middle) <= DIALOG_BAND and b > FLOOR]
    dialog = statistics.median(at_dialog)
    stretch = quiet_stretch(reference, middle)
    quiet = quiet_end = None
    if stretch is not None:
        part = audible(values[stretch[0] : stretch[1]])
        end = audible(values[stretch[1] - (stretch[1] - stretch[0]) // 3 : stretch[1]])
        quiet = statistics.median(part) - dialog if part else None
        quiet_end = statistics.median(end) - dialog if end else None
    return Stats(dialog, loudest(values, dialog), max(audible(values)) - dialog, quiet, quiet_end)


def named_stats(name: str, reference: Sequence[float], values: Sequence[float]) -> Stats:
    """`stats()`, or an exit that names the variant whose sound has nothing to measure (silent, empty, misaligned)."""
    try:
        return stats(reference, values)
    except (statistics.StatisticsError, ValueError) as e:
        raise SystemExit(f"{name}: nothing to measure, the sound is silent or empty where the input plays ({e})") from e


def pick_excerpts(values: Sequence[float], bursts: int) -> list[tuple[float, float]]:
    """
    Seconds (start, end) of the excerpts of `--auto`: the loudest bursts, each with 10 s before (the filter settles on
    the dialog) and 3 s after, at least 20 s apart, and the longest quiet stretch with 15 s before, at most 60 s of it.
    Overlapping ones are merged, in the order of the file.
    """
    dialog = dialog_level(values)
    peaks: list[int] = []
    for index in sorted(range(len(values)), key=lambda i: values[i], reverse=True):
        if len(peaks) == bursts or values[index] <= dialog:
            break
        if all(abs(index - peak) * STEP >= 20 for peak in peaks):
            peaks.append(index)
    spans = [(max(0.0, peak * STEP - 10), peak * STEP + 3) for peak in peaks]
    stretch = quiet_stretch(values, dialog)
    if stretch is not None:
        spans.append((max(0.0, stretch[0] * STEP - 15), min(stretch[1], stretch[0] + 600) * STEP))
    merged: list[tuple[float, float]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


# -- the sound server -----------------------------------------------------------------------------------------------


def run(*command: str) -> str:
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def momentary(path: Path) -> list[float]:
    """The momentary loudness of an audio file, every `STEP`."""
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-v",
            "verbose",
            "-i",
            str(path),
            "-af",
            "ebur128=framelog=verbose",
            "-f",
            "null",
            "-",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return parse_momentary(result.stderr)


def cut(source: Path, spans: Sequence[tuple[float, float]], target: Path) -> None:
    """The excerpts of the file, one after the other, as a WAV of 48 kHz stereo floats."""
    parts = [f"[0:a]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a{i}]" for i, (start, end) in enumerate(spans)]
    joined = "".join(f"[a{i}]" for i in range(len(spans))) + f"concat=n={len(spans)}:v=0:a=1[out]"
    run(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-filter_complex", ";".join([*parts, joined]), "-map", "[out]",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_f32le", str(target),
    )  # fmt: skip


def lab_config(index: int, profile: Profile, settings: LoudnessProfileConfig, sink: str) -> str:
    """
    The configuration of the daemon's filter (`filter_config()` with `controls()`), with nodes of the lab's names
    (without the property of the daemon's filters), playing into the null sink `sink` at 100 %.
    """
    text = filter_config(f"lab{index}", f"Loudness lab {index}", True, controls(profile, settings))
    head, _, modules_text = text.partition("context.modules = ")
    modules: list[dict[str, Any]] = json.loads(modules_text)
    args = next(module["args"] for module in modules if module["name"] == "libpipewire-module-filter-chain")
    for side, suffix in (("capture.props", ""), ("playback.props", "_out")):
        props = args[side]
        props.pop("xtouch.loudness", None)
        props["node.name"] = f"{NAME}_filter{index}{suffix}"
        props.update(NO_RESTORE)
    args["playback.props"].update(
        {"target.object": sink, "node.dont-fallback": True, "node.dont-reconnect": True, "node.passive": False}
    )
    return f"{head}context.modules = {json.dumps(modules, indent=2)}\n"


def wait_for(what: str, condition: Any, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise SystemExit(f"{what} did not come within {timeout} s")
        time.sleep(0.1)


def sinks() -> list[dict[str, Any]]:
    return json.loads(run("pactl", "-f", "json", "list", "sinks"))


def stream_ids(kind: str, node_name: str) -> list[int]:
    """The indexes of the sink inputs or source outputs (`kind`) with this node name."""
    found = json.loads(run("pactl", "-f", "json", "list", kind))
    return [entry["index"] for entry in found if entry.get("properties", {}).get("node.name") == node_name]


@contextmanager
def null_sink(name: str) -> Iterator[str]:
    """
    A null sink of its own, at 100 % and unmuted, unloaded at the end: also when the load is interrupted, then found
    by its name.
    """
    module: str | None = None
    try:
        module = run(
            "pactl", "load-module", "module-null-sink", f"sink_name={name}",
            f"sink_properties=device.description={name}",
        ).strip()  # fmt: skip
        wait_for(name, lambda: any(sink["name"] == name for sink in sinks()))
        run("pactl", "set-sink-volume", name, "100%")
        run("pactl", "set-sink-mute", name, "0")
        yield name
    finally:
        for found in [module] if module else modules_of(name):
            subprocess.run(["pactl", "unload-module", found], check=False)


def modules_of(sink: str) -> list[str]:
    """The indexes of the null sink modules that made a sink of this name."""
    loaded = json.loads(run("pactl", "-f", "json", "list", "modules"))
    return [
        str(entry["index"])
        for entry in loaded
        if entry.get("name") == "module-null-sink" and f"sink_name={sink}" in str(entry.get("argument", ""))
    ]


@contextmanager
def process(command: Sequence[str]) -> Iterator[subprocess.Popen[bytes]]:
    """A process that ends (terminated, killed after 5 s) at the end."""
    child = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def full_volume(kind: str, node_name: str) -> None:
    """Sets the streams of a node name to 100 %: whatever WirePlumber restored, the levels are absolute."""
    for index in stream_ids(kind, node_name):
        command = "set-sink-input-volume" if kind == "sink-inputs" else "set-source-output-volume"
        run("pactl", command, str(index), "100%")


@dataclass(frozen=True)
class Variant:
    name: str
    profile: Profile
    settings: LoudnessProfileConfig


def variant(spec: str) -> Variant:
    """`night` or `night:compress_ratio=6,max_lift=6`: a profile with its defaults, and overrides."""
    profile, _, rest = spec.partition(":")
    if profile not in get_args(Profile):
        raise argparse.ArgumentTypeError(f"no profile {profile} ({', '.join(get_args(Profile))})")
    base = LoudnessConfig().of(profile)  # type: ignore[arg-type]
    overrides = dict(pair.split("=", 1) for pair in rest.split(",") if pair)
    try:
        settings = type(base).model_validate({**base.model_dump(), **overrides})
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e
    return Variant(spec, profile, settings)  # type: ignore[arg-type]


def record(clip: Path, variants: Sequence[Variant], directory: Path) -> list[Path]:
    """Plays the clip through each variant's filter at once, and records each into a WAV of its own."""
    recordings = [directory / f"out{index}.wav" for index in range(len(variants))]
    with ExitStack() as stack:
        filters: list[str] = []
        for index, chosen in enumerate(variants):
            sink = stack.enter_context(null_sink(f"{NAME}_null{index}"))
            path = directory / f"filter{index}.conf"
            path.write_text(lab_config(index, chosen.profile, chosen.settings, sink), encoding="utf-8")
            stack.enter_context(process(["pipewire", "-c", str(path)]))
            filters.append(f"{NAME}_filter{index}")
        for name in filters:
            wait_for(name, lambda name=name: any(sink["name"] == name for sink in sinks()))
            full_volume("sink-inputs", f"{name}_out")
        recorders = []
        for index, path in enumerate(recordings):
            name = f"{NAME}_rec{index}"
            props = {"stream.capture.sink": True, "node.name": name, "node.link-group": LINK_GROUP, **NO_RESTORE}
            command = ["pw-record", "--target", f"{NAME}_null{index}", "--format", "f32", "--volume", "1.0",
                       "-P", json.dumps(props), str(path)]  # fmt: skip
            recorders.append(stack.enter_context(process(command)))
            wait_for(name, lambda name=name: bool(stream_ids("source-outputs", name)))
            full_volume("source-outputs", name)
        time.sleep(1.0)
        players = []
        for index, name in enumerate(filters):
            props = {"node.name": f"{NAME}_play{index}", "node.link-group": LINK_GROUP, **NO_RESTORE}
            command = ["pw-cat", "-p", "--target", name, "--volume", "1.0", "-P", json.dumps(props), str(clip)]
            players.append(stack.enter_context(process(command)))
        for player in players:
            player.wait()
        time.sleep(2.0)
        for recorder in recorders:
            recorder.terminate()
            recorder.wait(5)
    return recordings


def table(rows: Sequence[tuple[str, Stats]]) -> str:
    def number(value: float | None) -> str:
        return "-" if value is None else f"{value:+.1f}"

    width = max(len(name) for name, _ in rows)
    lines = [f"{'variant':<{width}} {'dialog LUFS':>11} {'loudest 3%':>10} {'peak':>6} {'quiet':>6} {'quiet end':>9}"]
    lines += [
        f"{name:<{width}} {s.dialog:>11.1f} {number(s.loudest):>10} {number(s.peak):>6} {number(s.quiet):>6} "
        f"{number(s.quiet_end):>9}"
        for name, s in rows
    ]
    return "\n".join(lines)


def _exit(signum: int, _frame: object) -> None:
    """
    A SIGTERM or SIGHUP ends the lab as Ctrl+C does: through the `finally` blocks that clean up. Another one meanwhile
    (e.g. from `uv run` and from `kill` both) is ignored, so it doesn't cut the cleanup short.
    """
    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(number, signal.SIG_IGN)
    raise SystemExit(128 + signum)


def main(argv: Sequence[str] | None = None) -> None:
    signal.signal(signal.SIGTERM, _exit)
    signal.signal(signal.SIGHUP, _exit)
    parser = argparse.ArgumentParser(
        description="Plays an audio file through the daemon's loudness filter in several variants at once and "
        "compares what comes out with what goes in: the dialog (LUFS), the loudest 3 %% and the loudest moment over "
        "the dialog, and the longest quiet stretch under it (all of it, and its last third). It touches PipeWire "
        "only with temporary null sinks (one per variant), its own filter processes, a player and a recorder per "
        "variant; nothing plays on a sound device, and all of it ends and is unloaded at the end.",
        epilog="Needs PipeWire with pipewire-pulse, pactl, pw-cat, pw-record, ffmpeg and lsp-plugins-lv2.",
    )
    parser.add_argument("file", type=Path, help="the audio (or video) file")
    parser.add_argument("--at", action="append", default=[], help="an excerpt from mm:ss (repeatable)")
    parser.add_argument(
        "--len", dest="lengths", action="append", type=float, default=[], help="seconds of the excerpt (with --at)"
    )
    parser.add_argument("--auto", action="store_true", help="the loudest bursts and the longest quiet stretch")
    parser.add_argument("--bursts", type=int, default=8, help="how many bursts --auto picks")
    parser.add_argument(
        "--variant",
        dest="variants",
        action="append",
        type=variant,
        default=[],
        help="a profile and overrides, e.g. night:compress_ratio=6,max_lift=6 (repeatable; default: movies, night)",
    )
    parser.add_argument("--keep", type=Path, help="keep the clip, the configurations and the recordings here")
    args = parser.parse_args(argv)
    variants: list[Variant] = args.variants or [variant("movies"), variant("night")]
    for tool in ("pactl", "pw-cat", "pw-record", "pipewire", "ffmpeg"):
        if shutil.which(tool) is None:
            raise SystemExit(f"{tool} is not installed")

    directory = args.keep or Path(tempfile.mkdtemp(prefix="loudness-lab-"))
    directory.mkdir(parents=True, exist_ok=True)
    try:
        spans: list[tuple[float, float]] = []
        if args.at:
            if len(args.lengths) != len(args.at):
                raise SystemExit("each --at needs its --len")
            for at, length in zip(args.at, args.lengths, strict=True):
                minutes, _, seconds = at.rpartition(":")
                start = int(minutes or 0) * 60 + float(seconds)
                spans.append((start, start + length))
        elif args.auto:
            spans = pick_excerpts(momentary(args.file), args.bursts)
        clip = directory / "clip.wav"
        if spans:
            print("excerpts:", ", ".join(f"{s // 60:.0f}:{s % 60:04.1f}+{e - s:.0f}s" for s, e in spans))
            cut(args.file, spans, clip)
        else:
            run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(args.file), "-ar", "48000",
                "-ac", "2", "-c:a", "pcm_f32le", str(clip))  # fmt: skip
        reference = momentary(clip)
        recordings = record(clip, variants, directory)
        rows = [("input", named_stats("the input", reference, reference))]
        for chosen, path in zip(variants, recordings, strict=True):
            values = momentary(path)
            if len(audible(values)) < 10:
                raise SystemExit(f"{chosen.name}: the recording {path} is silent or empty: did its filter start?")
            lag = align(reference, values, max_lag=min(len(values) - 1, round(10 / STEP)))
            rows.append((chosen.name, named_stats(chosen.name, reference, values[lag:])))
            print(f"{chosen.name}: the recording starts {lag * STEP:.1f} s before the playback", file=sys.stderr)
        print(table(rows))
    finally:
        if args.keep is None:
            shutil.rmtree(directory, ignore_errors=True)


if __name__ == "__main__":
    main()
