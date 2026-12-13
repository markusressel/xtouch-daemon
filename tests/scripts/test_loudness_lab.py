"""The analysis of the loudness lab (scripts/loudness_lab.py): its PipeWire parts are not tested."""

import importlib.util
import math
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[2] / "scripts" / "loudness_lab.py"
_spec = importlib.util.spec_from_file_location("loudness_lab", PATH)
assert _spec is not None
assert _spec.loader is not None
lab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lab)


def test_the_momentary_loudness_comes_from_the_log_of_ffmpeg() -> None:
    log = (
        "[Parsed_ebur128_0 @ 0x1] t: 0.0999792  TARGET:-23 LUFS    M:-120.7 S:-120.7     I: -70.0 LUFS\n"
        "[Parsed_ebur128_0 @ 0x1] Summary:\n"
        "[Parsed_ebur128_0 @ 0x1] t: 0.199979   TARGET:-23 LUFS    M: -18.5 S:-20.1     I: -19.0 LUFS\n"
    )
    assert lab.parse_momentary(log) == [-120.7, -18.5]


def test_a_recording_is_aligned_and_compared_with_the_input() -> None:
    # dialog at -20, a scream at -8, a quiet stretch of rumble at -45
    reference = [-20.0 + 2 * math.sin(i) for i in range(100)] + [-8.0] * 5 + [-20.0] * 50 + [-45.0] * 40
    reference += [-20.0 + math.cos(i) for i in range(50)]
    # the filter: 3 dB louder, the scream 6 dB lower, the rumble lifted by 5 dB; the recording starts 2.5 s early
    out = [value + 3 for value in reference]
    out[100:105] = [-11.0] * 5
    out[155:195] = [-37.0] * 40
    recording = [-math.inf] * 25 + out

    lag = lab.align(reference, recording, max_lag=40)
    assert lag == 25
    before, after = lab.stats(reference, reference), lab.stats(reference, recording[lag:])
    assert after.dialog == pytest.approx(before.dialog + 3)
    assert after.peak == pytest.approx(before.peak - 6)
    assert (before.quiet, after.quiet) == pytest.approx((-25.0, -20.0))
