"""
What the daemon learned about the touch sensors of the faders (see `hardware.touch_watch`), kept in its state
directory (`touch-sensors.json`), so a fader whose sensor fails is marked again right after a restart, before it
fails once more. Errors are logged, never raised: the daemon learns anew without the file.
"""

import json
import logging
from pathlib import Path

from xtouch_daemon.hardware.touch_watch import TouchWatch

_LOGGER = logging.getLogger(__name__)

TOUCH_SENSORS_FILE_NAME = "touch-sensors.json"
"""The file of the records of the touch sensors, in the state directory of the daemon."""


def keep(watch: TouchWatch, path: Path) -> None:
    """Restores the records of `watch` from `path`, and keeps them there whenever they change."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            watch.restore(data)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        _LOGGER.warning(f"Can't read what was learned about the touch sensors from {path}: {e}")
    if marked := watch.marked:
        numbers = ", ".join(str(index + 1) for index in sorted(marked))
        _LOGGER.info(f"Faders whose touch sensor failed before (from {path.name}): {numbers}")
    watch.on_change = lambda: _write(watch, path)


def _write(watch: TouchWatch, path: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # whole or not at all
        temporary = path.with_name(f".{path.name}.tmp")
        temporary.write_text(json.dumps(watch.export(), indent=1) + "\n", encoding="utf-8")
        temporary.replace(path)
    except OSError as e:
        _LOGGER.warning(f"Can't keep what was learned about the touch sensors in {path}: {e}")
