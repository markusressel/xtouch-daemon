"""
What the daemon costs (docs/development/performance.md): the time its commands take to start, what they import, a
scan of the processes, and what the daemon does per event, measured with the fakes of the tests by
tests/perf/bench_daemon.py. Prints a table; with a saved baseline, the change of each measure against it.

    uv run python scripts/bench.py                  # the table, against .build/bench.json if there is one
    uv run python scripts/bench.py --save           # ... and saves this run as the baseline
    uv run python scripts/bench.py --baseline FILE  # against another file (e.g. one saved on main)

Report only: times depend on the machine and its load, so nothing here fails on them. The counts (calls, messages,
resolver runs) are exact; the guards in the tests check those that must not grow.
"""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / ".build" / "bench.json"
HARNESS = "tests/perf/bench_daemon.py"
HEAVY = (
    "PyQt6",
    "pulsectl",
    "dbus_fast",
    "aiomqtt",
    "paho",
    "websockets",
    "prometheus_client",
    "haad_mqtt_autodiscovery",
)
"""Libraries a command imports only when it uses them (the GUI's Qt, the sound server, D-Bus, MQTT, ...)."""
COMMANDS = (("--version",), ("status", "--help"), ("mode", "--help"), ("run", "--help"))
"""Commands that start and end without touching anything: what their start costs."""

type Results = dict[str, tuple[float, str]]


def python(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, check=True, cwd=ROOT)


def import_time(module: str, runs: int) -> float:
    """The fastest of `runs` imports of the module, in ms, as `-X importtime` measures it (without the interpreter)."""
    best = float("inf")
    for _ in range(runs):
        last = python("-X", "importtime", "-c", f"import {module}").stderr.strip().splitlines()[-1]
        best = min(best, int(last.split("|")[1]) / 1000)
    return best


def command_time(args: tuple[str, ...], runs: int) -> float:
    """The fastest of `runs` runs of `xtouch-daemon <args>`, in ms, with the start of the interpreter."""
    best = float("inf")
    for _ in range(runs):
        start = time.perf_counter()
        python("-m", "xtouch_daemon", *args)
        best = min(best, (time.perf_counter() - start) * 1000)
    return best


def imported(module: str) -> list[str]:
    """The HEAVY libraries an import of the module brings along."""
    code = f"import sys, {module}; print(' '.join(name for name in {HEAVY!r} if name in sys.modules))"
    return python("-c", code).stdout.split()


def process_scan(runs: int) -> float:
    """The median ms of a scan of the processes of this machine (read only)."""
    code = (
        "import time, statistics\n"
        "from xtouch_daemon.system.processes import running_processes\n"
        "times = []\n"
        f"for _ in range({runs * 4}):\n"
        "    start = time.perf_counter(); running_processes(); times.append(time.perf_counter() - start)\n"
        "print(statistics.median(times) * 1000)"
    )
    return float(python("-c", code).stdout)


def harness() -> Results:
    """The BENCH lines of the harness of the daemon (see tests/perf/bench_daemon.py)."""
    output = subprocess.run(
        [sys.executable, "-m", "pytest", HARNESS, "-p", "no:xdist", "-p", "no:randomly", "-q", "-s"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if output.returncode != 0:
        sys.exit(f"the harness failed:\n{output.stdout}\n{output.stderr}")
    results: Results = {}
    for line in output.stdout.splitlines():
        if match := re.match(r"BENCH (.+)\t(\S+)\t(\S+)$", line):
            results[match[1]] = (float(match[2]), match[3])
    return results


def measure(runs: int) -> tuple[Results, list[str]]:
    results: Results = {
        "import xtouch_daemon.cli": (import_time("xtouch_daemon.cli", runs), "ms"),
        # what `run` imports: the daemon, the sound server, MQTT, ...
        "import xtouch_daemon.cli.daemon": (import_time("xtouch_daemon.cli.daemon", runs), "ms"),
    }
    for args in COMMANDS:
        results[f"xtouch-daemon {' '.join(args)}"] = (command_time(args, runs), "ms")
    loaded = imported("xtouch_daemon.cli")
    results["heavy libraries of import xtouch_daemon.cli"] = (len(loaded), "count")
    results["scan of the processes (this machine)"] = (process_scan(runs), "ms")
    results.update(harness())
    return results, loaded


def change(value: float, before: float | None) -> str:
    if before is None:
        return ""
    if before == value:
        return "="
    if before == 0:
        return "new"
    return f"{(value - before) / before * 100:+.0f} %"


def table(results: Results, baseline: Results) -> str:
    width = max(len(name) for name in results)
    lines = [f"{'measure':<{width}}  {'value':>10}  {'unit':<5}  {'baseline':>10}  change"]
    for name, (value, unit) in results.items():
        before = baseline.get(name, (None, ""))[0]
        shown = "" if before is None else f"{before:10.3f}"
        lines.append(f"{name:<{width}}  {value:10.3f}  {unit:<5}  {shown:>10}  {change(value, before)}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--baseline", type=Path, default=BASELINE, help="the run to compare with")
    parser.add_argument("--save", action="store_true", help="save this run as the baseline")
    parser.add_argument("--runs", type=int, default=5, help="runs of each command (the fastest counts)")
    options = parser.parse_args()
    results, loaded = measure(options.runs)
    baseline: Results = {}
    if options.baseline.exists():
        baseline = {name: (value, unit) for name, (value, unit) in json.loads(options.baseline.read_text()).items()}
    print(table(results, baseline))
    print(f"\nimport xtouch_daemon.cli brings: {', '.join(loaded) or 'none of ' + ', '.join(HEAVY)}")
    if options.save:
        options.baseline.parent.mkdir(parents=True, exist_ok=True)
        options.baseline.write_text(json.dumps(results, indent=1) + "\n")
        print(f"saved as the baseline: {options.baseline}")
    elif baseline:
        print(f"baseline: {options.baseline}")


if __name__ == "__main__":
    main()
