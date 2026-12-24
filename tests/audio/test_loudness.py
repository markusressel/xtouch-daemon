"""Loudness filters: a `pipewire` per filter, switched by `pw-cli`, its streams moved back at the end."""

import asyncio
import logging
import stat
from dataclasses import replace
from pathlib import Path

import pytest

from tests.support.audio import FakeBackend, stream
from xtouch_daemon.audio import filters as filters_module
from xtouch_daemon.audio import loudness as loudness_module
from xtouch_daemon.audio.loudness import PLUGIN, PROPERTY, LoudnessFilters, Wanted, controls, sink_name, speed
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.config.loudness import LoudnessConfig, NightConfig, Profile, SpeechConfig

pytestmark = pytest.mark.looptime(False)


def script(path: Path, body: str) -> None:
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def bin(tmp_path: Path) -> Path:
    """A `pipewire` that logs how it was started and runs until killed, a `pw-cli` that logs its arguments."""
    script(tmp_path / "pipewire", f'echo "$@" >> {tmp_path}/pipewire.log; exec sleep 60')
    script(tmp_path / "pw-cli", f'for a in "$@"; do echo "$a"; done >> {tmp_path}/pw-cli.log')
    return tmp_path


def filters(bin: Path, backend: FakeBackend, installed: bool = True) -> LoudnessFilters:
    return LoudnessFilters(
        bin / "run", backend, str(bin / "pipewire"), str(bin / "pw-cli"), installed=lambda: installed
    )


async def until(condition: object) -> None:
    for _ in range(500):
        if condition():  # type: ignore[operator]
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the condition did not come true")


async def test_a_filter_runs_switches_and_gives_its_streams_back(
    bin: Path, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    # (the state here never tells that the streams left: no waiting for it)
    monkeypatch.setattr(filters_module, "LEAVE_TIMEOUT", 0.0)
    monkeypatch.setattr(filters_module, "LEAVE_SETTLE", 0.0)
    loudness = filters(bin, backend)
    loudness.want({"browser": Wanted("Browser", True, "music")})
    await until(lambda: (bin / "pipewire.log").exists())
    config = (bin / "run" / "loudness-browser.conf").read_text()
    assert PLUGIN in config
    assert f'"{PROPERTY}": "browser"' in config
    # both nodes: a suspend would free the plugins and load them again, which can deadlock (see `STAY_LOADED`)
    assert config.count('"session.suspend-timeout-seconds": 0') == 2
    assert '"level": -10.0' in config
    assert (bin / "pipewire.log").read_text().split() == ["-c", str(bin / "run" / "loudness-browser.conf")]

    loudness.toggle("browser")
    await until(lambda: (bin / "pw-cli.log").exists())
    assert not loudness.is_on("browser")
    assert (bin / "pw-cli.log").read_text().splitlines() == [
        "set-param",
        sink_name("browser"),
        "Props",
        '{ params = [ "ag:enabled" 0.0 "comp:enabled" 0.0 ] }',
    ]

    # the next profile, set on the running filter; the configuration's again with a reload
    assert loudness.next_profile("browser") == "movies"
    await until(lambda: '"ag:drift" 5.0' in (bin / "pw-cli.log").read_text())
    loudness.want({"browser": Wanted("Browser", True, "music")})
    assert loudness.profile("browser") == "movies"
    loudness.want({"browser": Wanted("Browser", True, "speech")})
    assert loudness.profile("browser") == "speech"
    # changed settings of its profile: set on the running filter
    louder = LoudnessConfig(speech=SpeechConfig(level=-7.0))
    loudness.want({"browser": Wanted("Browser", True, "speech")}, louder)
    await until(lambda: '"ag:level" -7.0' in (bin / "pw-cli.log").read_text())

    output = replace(stream(50, "pipewire", volume=40, muted=True), sink="speaker", loudness="browser")
    on_filter = replace(stream(1, volume=100), sink=sink_name("browser"))
    elsewhere = replace(stream(2, "Spotify", "spotify"), sink="speaker")
    loudness.update(AudioState(streams=(on_filter, elsewhere), filters=(output,)))
    running_while_moved: list[bool] = []
    move = backend.move_stream

    async def moved(index: int, sink: str) -> None:
        running_while_moved.append(loudness.runs("browser"))
        await move(index, sink)

    backend.move_stream = moved  # type: ignore[method-assign]
    await loudness.close()
    # ending, it runs no more: the strip doesn't move the browser back into it while it moves out
    assert running_while_moved == [False]
    # as loud as through the filter, and to where it played: nothing jumps, nothing pauses
    assert backend.calls == [
        ("set_stream_volume", 1, 40),
        ("set_stream_mute", 1, True),
        ("move_stream", 1, "speaker"),
    ]
    assert not loudness.runs("browser")


async def test_without_the_plugin_no_filter_runs(
    bin: Path, backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    loudness = filters(bin, backend, installed=False)
    with caplog.at_level(logging.WARNING):
        loudness.want({"browser": Wanted("Browser", True, "music")})
        loudness.want({"browser": Wanted("Browser", True, "music")})

    assert not loudness.runs("browser")
    assert [record.message for record in caplog.records if "lsp-plugins-lv2" in record.message][:2] == [
        "loudness of browser: the Autogain of LSP Plugins is not installed (lsp-plugins-lv2): the channels play "
        "without it"
    ]
    await loudness.close()


async def test_nothing_starts_once_the_filters_close(bin: Path, backend: FakeBackend) -> None:
    loudness = filters(bin, backend)
    await loudness.close()
    # e.g. a command of Home Assistant during the stop
    loudness.want({"browser": Wanted("Browser", True, "music")})
    assert not loudness.runs("browser")


@pytest.mark.parametrize(
    ("decibels_per_second", "plugin"),
    [(0.5, (1, 1000.0)), (2.0, (3, 1500.0)), (12.0, (7, 1000.0)), (100.0, (12, 240.0)), (0.1, (0, 1000.0))],
)
def test_a_speed_is_an_amount_over_a_time(decibels_per_second: float, plugin: tuple[int, float]) -> None:
    index, milliseconds = speed(decibels_per_second)
    assert (index, milliseconds) == plugin
    assert loudness_module.AMOUNTS[index] / milliseconds * 1000 == pytest.approx(decibels_per_second)


async def test_what_was_switched_by_hand_comes_back_until_the_configuration_changes(
    bin: Path, backend: FakeBackend, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(filters_module, "LEAVE_TIMEOUT", 0.0)
    monkeypatch.setattr(filters_module, "LEAVE_SETTLE", 0.0)
    memory = bin / "state" / "loudness.json"

    async def start(on: bool, profile: Profile) -> LoudnessFilters:
        loudness = LoudnessFilters(
            bin / "run", backend, str(bin / "pipewire"), str(bin / "pw-cli"), installed=lambda: True, memory=memory
        )
        loudness.want({"browser": Wanted("Browser", on, profile)})
        return loudness

    first = await start(True, "music")
    first.toggle("browser")
    first.set_profile("browser", "speech")
    await first.close()
    # a restart: as switched by hand
    again = await start(True, "music")
    assert (again.is_on("browser"), again.profile("browser")) == (False, "speech")
    await again.close()
    # the configuration changed since: it wins
    changed = await start(False, "music")
    assert (changed.is_on("browser"), changed.profile("browser")) == (False, "music")
    await changed.close()
    # a broken file: the configuration
    memory.write_text("{")
    broken = await start(True, "music")
    assert (broken.is_on("browser"), broken.profile("browser")) == (True, "music")
    await broken.close()


def test_night_turns_screams_down_with_its_compressor() -> None:
    values = controls("night", NightConfig(level=-10.0, compress_above=4.0, compress_ratio=6.0))
    # the threshold, -6 dBFS, as a factor of full scale
    assert values["comp:al"] == pytest.approx(0.501187, abs=1e-6)
    assert values["comp:cr"] == 6.0
    assert values["ag:level"] == -10.0
    # a threshold over full scale is full scale, one under the compressor's lowest (-60 dB) its lowest
    assert controls("night", NightConfig(level=-2.0, compress_above=6.0))["comp:al"] == 1.0
    assert controls("night", NightConfig(level=-40.0, compress_above=-24.0))["comp:al"] == pytest.approx(0.001)
    # the makeup goes with the compression: 2 dB at the default ratio, none at a ratio of 1
    assert controls("night", NightConfig())["comp:mk"] == pytest.approx(10 ** (2 / 20))
    assert controls("night", NightConfig(compress_ratio=1.0))["comp:mk"] == 1.0


def test_the_other_profiles_pass_through_the_compressor_as_they_are() -> None:
    night = controls("night", NightConfig())
    for profile in ("music", "movies", "speech"):
        values = controls(profile, LoudnessConfig().of(profile))
        assert (values["comp:cr"], values["comp:al"]) == (1.0, 1.0)
        # the same controls as night: switching to and from it sets them by pw-cli, the graph stays
        assert values.keys() == night.keys()


async def test_rec_steps_through_the_profiles_of_the_channel(bin: Path, backend: FakeBackend) -> None:
    loudness = filters(bin, backend)
    loudness.want({"browser": Wanted("Browser", True, "movies", ("movies", "night"))})
    assert [loudness.next_profile("browser") for _ in range(3)] == ["night", "movies", "night"]
    # a profile set from elsewhere (the mixer) that is not among them: the first next
    loudness.set_profile("browser", "music")
    assert loudness.next_profile("browser") == "movies"
    # a reload whose list leaves out the profile it plays: the configured one
    assert loudness.next_profile("browser") == "night"
    loudness.want({"browser": Wanted("Browser", True, "movies", ("music", "movies"))})
    assert loudness.profile("browser") == "movies"
    await loudness.close()
