import asyncio
from dataclasses import replace

import pytest

from tests.support.audio import FakeBackend, stream
from tests.support.hardware import RecordingSurface
from tests.support.launch import FakeLauncher
from tests.support.strips import ID, build, leds
from tests.support.tasks import settle
from xtouch_daemon.audio.loudness import sink_name
from xtouch_daemon.audio.meter import CaptureTarget
from xtouch_daemon.audio.model import AudioState, Capture, Direction
from xtouch_daemon.config.audio_strips import AppsStripConfig, AutoStripConfig
from xtouch_daemon.hardware import protocol
from xtouch_daemon.hardware.protocol import Button, Color, Led, RingMode
from xtouch_daemon.strips import look_of
from xtouch_daemon.strips.apps import MOVE_RETRY, MOVE_TRIES, AppGroupStrip, AutoStrip
from xtouch_daemon.strips.base import Look, StripController, StripEnv

BROWSERS = ("brave", "firefox")


def group(surface: RecordingSurface, env: StripEnv, meter: bool = True) -> AppGroupStrip:
    return AppGroupStrip(surface.strips[0], env, ID, BROWSERS, Look("Browser", "yellow", meter))


def state(*streams: object) -> AudioState:
    return AudioState(streams=streams)  # type: ignore[arg-type]


# -- application groups -------------------------------------------------------------------------------------------


async def test_a_group_without_streams_is_idle_and_dark(surface: RecordingSurface, env: StripEnv) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, "Spotify", "spotify")))
    await surface.settled()

    s = surface.strips[0]
    assert s.color == Color.BLACK
    assert s.text == ["Browser", "idle"]
    assert surface.faders(0)[-1] == 0


async def test_a_group_lit_when_idle_keeps_its_backlight(surface: RecordingSurface, env: StripEnv) -> None:
    config = AppsStripConfig(type="apps", match=BROWSERS, label="Browser", color="yellow", lit_when_idle=True)
    strip = build(config, surface.strips[0], env, {})
    strip.update(state(stream(1, "Spotify", "spotify")))
    await surface.settled()

    s = surface.strips[0]
    assert s.color == Color.YELLOW
    assert s.text == ["Browser", "idle"]
    # it never played: no volume to show, the fader stays down
    assert surface.faders(0)[-1] == 0


async def test_a_group_lit_when_idle_keeps_its_fader_for_the_next_stream(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    config = AppsStripConfig(type="apps", match=("mumble",), label="VoIP", color="yellow", lit_when_idle=True)
    strip = build(config, surface.strips[0], env, {})
    strip.update(state(stream(1, "Mumble", "mumble", volume=70)))
    # Mumble quits, the slot still shows the channel
    strip.update(state())
    await surface.settled()
    assert surface.strips[0].text == ["VoIP", "70%"]
    assert surface.faders(0)[-1] == protocol.fader_value(0.7)

    strip.on_fader(0.4)
    await settle()
    assert backend.calls == []
    strip.update(state(stream(2, "Mumble", "mumble", volume=70)))
    await settle()
    assert backend.calls == [("set_stream_volume", 2, 40)]


async def test_a_group_shows_its_loudest_stream(surface: RecordingSurface, env: StripEnv) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, "Brave", volume=80), stream(2, "Firefox", "firefox", volume=60)))
    await surface.settled()

    s = surface.strips[0]
    assert s.color == Color.YELLOW
    assert s.text == ["Browser", "80%"]
    assert surface.faders(0)[-1] == protocol.fader_value(0.8)


async def test_the_fader_sets_all_streams_of_the_group(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, volume=80), stream(2, "Firefox", "firefox", volume=60)))

    strip.on_fader(0.4)
    await settle()

    assert sorted(backend.calls) == [("set_stream_volume", 1, 40), ("set_stream_volume", 2, 40)]


async def test_a_new_stream_gets_the_volume_of_the_group(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, volume=40)))

    strip.update(state(stream(1, volume=40), stream(3, volume=100)))
    await settle()

    assert backend.calls == [("set_stream_volume", 3, 40)]
    assert surface.strips[0].text[1] == "40%"


async def test_streams_that_start_one_after_the_other_all_get_the_volume_of_the_group(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    # a game whose streams start at 0 %, one after the other
    strip = group(surface, env)
    strip.group_volume = 74
    strip.update(state(stream(1, volume=0)))
    # the sound server has not reported the 74 % of the first one yet
    strip.update(state(stream(1, volume=0), stream(2, volume=0)))
    strip.update(state(stream(1, volume=0), stream(2, volume=0), stream(3, volume=0)))
    await settle()

    assert backend.calls == [("set_stream_volume", 1, 74), ("set_stream_volume", 2, 74), ("set_stream_volume", 3, 74)]
    assert strip.group_volume == 74

    # once it has reported it, a change elsewhere is followed again
    strip.update(state(stream(1, volume=74), stream(2, volume=74), stream(3, volume=74)))
    strip.update(state(stream(1, volume=50), stream(2, volume=74), stream(3, volume=74)))
    assert strip.group_volume == 74
    strip.update(state(stream(1, volume=50), stream(2, volume=50), stream(3, volume=50)))
    assert strip.group_volume == 50


async def test_a_stream_whose_volume_is_not_known_yet_gives_the_group_no_volume(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    # a game at its first start: short streams that read 0 % before WirePlumber gives them their volume, then its own
    strip = group(surface, env)
    strip.update(state(stream(1, volume=0, ready=False)))
    strip.update(state())
    strip.update(state(stream(2, volume=0, ready=False)))
    strip.update(state(stream(2, volume=100)))
    strip.update(state(stream(2, volume=100), stream(3, volume=0, ready=False)))
    await settle()

    assert backend.calls == []
    assert strip.group_volume == 100


async def test_before_the_first_stream_a_new_stream_keeps_its_volume(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, volume=70)))
    await settle()

    assert backend.calls == []
    assert strip.group_volume == 70


async def test_a_volume_changed_elsewhere_is_followed(surface: RecordingSurface, env: StripEnv) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, volume=70)))
    strip.update(state(stream(1, volume=30)))

    assert surface.strips[0].text[1] == "30%"
    assert strip.group_volume == 30


async def test_an_application_that_ends_puts_the_fader_away_and_back_when_it_returns(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, volume=70)))
    await surface.settled()

    strip.update(state())
    await surface.settled()
    s = surface.strips[0]
    assert s.text == ["Browser", "idle"]
    assert surface.faders(0)[-1] == 0
    assert s.ring == (0, RingMode.DOT)

    # while idle the fader does nothing; the next stream gets the volume the group had
    strip.on_fader(0.25)
    strip.on_encoder(3)
    await settle()
    assert backend.calls == []
    strip.update(state(stream(7, volume=100)))
    await surface.settled()
    assert backend.calls == [("set_stream_volume", 7, 70)]
    assert surface.faders(0)[-1] == protocol.fader_value(0.7)


async def test_mute_mutes_all_streams_unless_all_are_muted(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1, muted=True), stream(2, "Firefox", "firefox")))
    assert surface.strips[0].leds[Button.MUTE] == Led.OFF

    strip.on_button(Button.MUTE, True)
    await settle()
    assert sorted(backend.calls) == [("set_stream_mute", 1, True), ("set_stream_mute", 2, True)]

    backend.calls.clear()
    strip.update(state(stream(1, muted=True), stream(2, "Firefox", "firefox", muted=True)))
    assert surface.strips[0].leds[Button.MUTE] == Led.ON
    assert surface.strips[0].text[1] == "muted"
    strip.on_button(Button.MUTE, True)
    await settle()
    assert sorted(backend.calls) == [("set_stream_mute", 1, False), ("set_stream_mute", 2, False)]


async def test_mute_pressed_again_before_the_sound_server_reports_unmutes(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1)))

    strip.on_button(Button.MUTE, True)
    strip.on_button(Button.MUTE, True)
    await settle()

    assert backend.calls == [("set_stream_mute", 1, True), ("set_stream_mute", 1, False)]


async def test_a_new_stream_of_a_muted_group_starts_muted(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1)))
    strip.update(state(stream(1, muted=True)))
    # the game quits, and starts again
    strip.update(state())
    strip.update(state(stream(2)))
    await settle()

    assert ("set_stream_mute", 2, True) in backend.calls


async def test_a_stream_that_fails_is_logged_and_the_others_still_set(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend, caplog: pytest.LogCaptureFixture
) -> None:
    strip = group(surface, env)
    strip.update(state(stream(1), stream(2)))
    backend.failing.add("set_stream_volume")

    strip.on_fader(0.5)
    await settle()

    assert len(backend.calls) == 2
    assert "Browser: volume: set_stream_volume failed" in caplog.text


async def test_the_meter_shows_the_streams_of_the_group(surface: RecordingSurface, env: StripEnv) -> None:
    current = state(stream(1), stream(2, "Spotify", "spotify"), stream(3, "Firefox", "firefox", corked=True))

    assert group(surface, env).meter_targets(current) == {CaptureTarget("1", False), CaptureTarget("3", False)}
    assert group(surface, env, meter=False).meter_targets(current) == set()
    # the meter takes the level of a stream with its volume
    assert group(surface, env).target_gain(CaptureTarget("1", False), current) == current.streams[0].gain
    assert group(surface, env).target_gain(CaptureTarget("9", False), current) is None


async def test_a_stream_plays_while_it_is_not_paused(surface: RecordingSurface, env: StripEnv) -> None:
    strip = group(surface, env)
    current = state(stream(1), stream(3, corked=True))

    assert strip.is_playing(CaptureTarget("1", False), current)
    assert not strip.is_playing(CaptureTarget("3", False), current)
    assert not strip.is_playing(CaptureTarget("9", False), current)


# -- auto strips --------------------------------------------------------------------------------------------------


def auto(surface: RecordingSurface, env: StripEnv) -> AutoStrip:
    return AutoStrip(surface.strips[0], env, ID, {"WEBRTC VoiceEngine": "Discord"}, Look(color="cyan"))


async def test_an_auto_strip_without_application_is_dark_and_empty(surface: RecordingSurface, env: StripEnv) -> None:
    strip = auto(surface, env)
    strip.update(state(stream(1)))

    assert surface.strips[0].text == ["", ""]
    assert surface.strips[0].color == Color.BLACK


async def test_an_auto_strip_shows_its_application_under_its_alias(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = auto(surface, env)
    strip.assign("WEBRTC VoiceEngine")
    strip.update(state(stream(1, "WEBRTC VoiceEngine", "Discord", volume=60), stream(2)))

    assert surface.strips[0].text == ["Discord", "60%"]
    strip.on_fader(1.0)
    await settle()
    assert backend.calls == [("set_stream_volume", 1, 100)]


async def test_an_auto_strip_is_idle_while_its_application_holds_it(surface: RecordingSurface, env: StripEnv) -> None:
    strip = auto(surface, env)
    strip.assign("Brave")
    strip.update(state())

    assert surface.strips[0].text == ["Brave", "idle"]


async def test_a_held_application_keeps_its_fader_for_its_next_sound(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = auto(surface, env)
    strip.assign("Telegram")
    strip.update(state(stream(1, "Telegram", "telegram", volume=70)))
    # the notification sound ends at once, the slot holds the application
    strip.update(state())
    await surface.settled()
    assert surface.strips[0].text == ["Telegra", "70%"]
    assert surface.strips[0].color == Color.CYAN
    assert surface.faders(0)[-1] == protocol.fader_value(0.7)

    strip.on_fader(0.3)
    strip.on_button(Button.MUTE, True)
    await settle()
    assert backend.calls == []
    assert surface.strips[0].text == ["Telegra", "muted"]

    # the next sound, on this strip
    strip.update(state(stream(2, "Telegram", "telegram", volume=70)))
    await settle()
    assert sorted(backend.calls) == [("set_stream_mute", 2, True), ("set_stream_volume", 2, 30)]


async def test_what_is_set_while_held_waits_for_the_next_sound_after_the_hold(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = auto(surface, env)
    strip.assign("Telegram")
    strip.update(state(stream(1, "Telegram", "telegram", volume=70, muted=True)))
    strip.update(state())
    strip.on_fader(0.3)
    strip.on_button(Button.MUTE, True)  # unmutes
    await settle()
    # the hold ends; the next sound comes long after, on another strip, as the sound server restores it
    strip.assign(None)
    other = AutoStrip(surface.strips[1], env, ID, {}, Look())
    other.assign("Telegram")
    other.update(state(stream(2, "Telegram", "telegram", volume=70, muted=True)))
    await settle()
    assert sorted(backend.calls) == [("set_stream_mute", 2, False), ("set_stream_volume", 2, 30)]

    # applied once: the sound after it keeps what it has
    backend.calls.clear()
    other.assign(None)
    strip.assign("Telegram")
    strip.update(state(stream(3, "Telegram", "telegram", volume=55)))
    await settle()
    assert backend.calls == []


async def test_an_auto_strip_without_application_ignores_the_fader(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = auto(surface, env)
    strip.update(state())

    strip.on_fader(0.5)
    await settle()

    assert backend.calls == []


async def test_a_new_application_keeps_its_own_volume(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = auto(surface, env)
    strip.assign("Brave")
    strip.update(state(stream(1, volume=30)))
    strip.assign("Brave")  # the same application again changes nothing

    strip.assign("Spotify")
    strip.update(state(stream(2, "Spotify", "spotify", volume=90)))
    await settle()

    assert backend.calls == []
    assert surface.strips[0].text == ["Spotify", "90%"]


# -- assigning applications to auto strips ------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class ListSlot:
    """A slot that picks among a list of applications (a `PickSlot`), as the slots engine does."""

    def __init__(self, strip: AutoStrip, apps: list[str]):
        self.strip = strip
        self.apps = apps
        self.pinned = False
        self.pool: list[str] = []
        """The applications of a pool of your own, empty for `apps` and `auto`."""

    def position(self) -> tuple[int, int] | None:
        app = self.strip.app
        return (self.apps.index(app), len(self.apps)) if app in self.apps else None

    def pick(self, steps: int) -> None:
        if not self.apps:
            return
        app = self.strip.app
        index = self.apps.index(app) + steps if app in self.apps else (0 if steps > 0 else -1)
        self.strip.assign(self.apps[index % len(self.apps)])

    def toggle_pin(self) -> None:
        self.pinned = not self.pinned

    def pool_apps(self) -> tuple[str, ...]:
        return tuple(self.pool)


async def test_on_a_slot_of_a_pool_mute_mutes_all_its_applications(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = AutoStrip(surface.strips[0], env, ID, {}, Look())
    slot = ListSlot(strip, ["Factorio", "Raft"])
    slot.pool = ["Factorio", "Raft"]
    strip.slot = slot
    strip.assign("Factorio")
    strip.update(state(stream(1, "Factorio", "factorio"), stream(2, "Raft", "raft")))

    strip.on_button(Button.MUTE, True)
    await settle()
    assert sorted(backend.calls) == [("set_stream_mute", 1, True), ("set_stream_mute", 2, True)]


async def test_the_pick_knob_waits_for_its_slot(surface: RecordingSurface, env: StripEnv) -> None:
    strip = AutoStrip(surface.strips[0], env, ID, {}, Look(), encoder="pick")
    strip.update(state())
    strip.on_encoder(1)
    strip.on_encoder_press(True)
    assert surface.strips[0].ring == (0, RingMode.DOT)


async def test_a_single_application_is_at_the_start_of_the_ring(surface: RecordingSurface, env: StripEnv) -> None:
    strip = AutoStrip(surface.strips[0], env, ID, {}, Look(), encoder="pick")
    playing = state(stream(1, "Spotify"))
    strip.slot = ListSlot(strip, ["Spotify"])
    strip.slot.pick(1)
    strip.update(playing)
    assert surface.strips[0].ring == (1, RingMode.DOT)


async def test_the_pick_knob_says_which_one_and_whether_pinned(surface: RecordingSurface, env: StripEnv) -> None:
    strip = AutoStrip(surface.strips[0], env, ID, {}, Look(), encoder="pick")
    playing = state(stream(1, "Spotify"), stream(2, "Discord"))
    strip.slot = ListSlot(strip, ["Spotify", "Discord"])
    strip.update(playing)
    text = surface.strips[0].text

    strip.on_encoder(1)
    assert text[1] == "1/2"
    strip.on_encoder(1)
    assert text[1] == "2/2"
    strip.on_encoder_press(True)
    assert text[1] == "pinned"
    strip.on_encoder_press(True)
    assert text[1] == "auto"

    # nothing to pick: nothing to say
    strip.slot = ListSlot(strip, [])
    strip._end_notice()
    strip.on_encoder(1)
    assert strip.notice is None
    strip.close()


async def test_the_encoder_of_an_auto_strip_without_volume_does_nothing(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = auto(surface, env)
    strip.assign("Brave")
    strip.update(state())

    strip.on_encoder(2)
    await settle()

    assert backend.calls == []


def recording(app: str, binary: str, corked: bool = False) -> Capture:
    return Capture(30, app, binary, "mic", Direction.INPUT, corked)


async def test_the_rec_led_of_a_group_shows_whether_one_of_its_applications_records(
    surface: RecordingSurface, env: StripEnv
) -> None:
    strip = AppGroupStrip(
        surface.strips[0],
        env,
        ID,
        ("discord",),
        Look("VoIP", buttons=leds({Button.REC: "recording", Button.SOLO: "playing"})),
    )

    # it records without playing anything: the strip is idle, the LED is on all the same
    strip.update(AudioState(captures=(recording("WEBRTC VoiceEngine", "Discord"),)))
    assert surface.strips[0].leds[Button.REC] == Led.ON
    assert surface.strips[0].leds[Button.SOLO] == Led.OFF

    strip.update(AudioState(streams=(stream(1, "Discord", "discord"),)))
    assert surface.strips[0].leds[Button.REC] == Led.OFF
    assert surface.strips[0].leds[Button.SOLO] == Led.ON


async def test_the_rec_led_of_an_auto_strip_follows_its_application(surface: RecordingSurface, env: StripEnv) -> None:
    strip = AutoStrip(
        surface.strips[0], env, ID, {}, Look(buttons=leds({Button.REC: "recording", Button.SOLO: "default"}))
    )
    capturing = AudioState(captures=(recording("Discord", "discord"),))

    strip.update(capturing)
    assert surface.strips[0].leds[Button.REC] == Led.OFF

    strip.assign("Discord")
    strip.update(capturing)
    assert surface.strips[0].leds[Button.REC] == Led.ON
    # applications are never the default
    assert surface.strips[0].leds[Button.SOLO] == Led.OFF


# -- launch -------------------------------------------------------------------------------------------------------

MUMBLE = ("mumble", "mumble://markus@voice.example.org/Gaming")
VOIP = AppsStripConfig(type="apps", match=("discord", "mumble"), label="VoIP", launch=MUMBLE)


def launching_env(env: StripEnv, *processes: str) -> tuple[StripEnv, FakeLauncher]:
    launcher = FakeLauncher()
    return replace(env, launcher=launcher, processes=lambda: frozenset(processes)), launcher


def press_select(strip: StripController) -> None:
    strip.on_button(Button.SELECT, True)
    strip.on_button(Button.SELECT, False)


async def test_select_launches_the_application_of_a_group(surface: RecordingSurface, env: StripEnv) -> None:
    env, launcher = launching_env(env, "bash", "systemd")
    strip = build(VOIP, surface.strips[0], env, {})
    strip.update(state(stream(1, "Spotify", "spotify")))
    assert surface.strips[0].leds[Button.SELECT] == Led.OFF

    press_select(strip)
    press_select(strip)

    # once: the second press comes while it starts
    (command,) = launcher.spawned
    assert command[-3:] == ["--", *MUMBLE]
    assert surface.strips[0].leds[Button.SELECT] == Led.FLASH
    strip.update(state(stream(2, "Mumble", "mumble")))
    assert surface.strips[0].leds[Button.SELECT] == Led.ON


async def test_a_group_whose_process_runs_does_not_launch(surface: RecordingSurface, env: StripEnv) -> None:
    # a silent Mumble has no stream, its process runs
    env, launcher = launching_env(env, "mumble")
    strip = build(VOIP, surface.strips[0], env, {})
    strip.update(state())

    press_select(strip)

    assert launcher.spawned == []
    assert surface.strips[0].leds[Button.SELECT] == Led.ON


async def test_the_program_of_launch_counts_as_running(surface: RecordingSurface, env: StripEnv) -> None:
    env, launcher = launching_env(env, "ts3client")
    config = AppsStripConfig(type="apps", match=("teamspeak",), label="VoIP", launch=("ts3client",))
    strip = build(config, surface.strips[0], env, {})
    strip.update(state())

    press_select(strip)

    assert launcher.spawned == []


async def test_launch_when_running_launches_also_while_it_runs(surface: RecordingSurface, env: StripEnv) -> None:
    env, launcher = launching_env(env, "mumble")
    config = VOIP.model_copy(update={"launch_when_running": True})
    strip = build(config, surface.strips[0], env, {})
    strip.update(state())

    press_select(strip)

    assert len(launcher.spawned) == 1
    assert surface.strips[0].leds[Button.SELECT] == Led.ON


async def test_without_launch_select_does_nothing(surface: RecordingSurface, env: StripEnv) -> None:
    env, launcher = launching_env(env)
    strip = build(VOIP.model_copy(update={"launch": None}), surface.strips[0], env, {})
    strip.update(state())

    press_select(strip)

    assert launcher.spawned == []
    assert not strip.launches
    assert surface.strips[0].leds[Button.SELECT] == Led.OFF


async def test_with_launch_the_other_buttons_work_as_before(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    env, launcher = launching_env(env)
    strip = build(VOIP, surface.strips[0], env, {})
    assert strip.launches
    # before the first state, Select has nothing to go by
    press_select(strip)
    strip.update(state(stream(1, "Discord", "discord")))

    strip.on_button(Button.MUTE, True)
    await settle()

    assert launcher.spawned == []
    assert backend.calls == [("set_stream_mute", 1, True)]


async def test_select_launches_on_an_auto_strip_without_application(surface: RecordingSurface, env: StripEnv) -> None:
    env, launcher = launching_env(env)
    config = AutoStripConfig(type="auto", launch=("spotify",))
    strip = build(config, surface.strips[0], env, {})
    assert isinstance(strip, AutoStrip)
    strip.assign("Brave")
    strip.update(state(stream(1, "Brave")))

    press_select(strip)
    assert launcher.spawned == []
    assert surface.strips[0].leds[Button.SELECT] == Led.ON

    strip.assign(None)
    strip.update(state())
    press_select(strip)
    assert len(launcher.spawned) == 1
    assert surface.strips[0].leds[Button.SELECT] == Led.FLASH


def test_the_titles_of_groups_and_auto_strips(surface: RecordingSurface, env: StripEnv) -> None:
    assert group(surface, env).title == "Browser"
    strip = auto(surface, env)
    assert strip.title == "auto"
    strip.assign("WEBRTC VoiceEngine")
    assert strip.title == "Discord"


async def test_the_processes_of_the_presets_of_a_group_count_as_running(
    surface: RecordingSurface, env: StripEnv
) -> None:
    # a game from Steam that makes no sound: Steam's reaper runs, the `.exe` of the streams is no process name
    config = AppsStripConfig(type="apps", match=("@steam-games",), label="Game", launch=("steam",))
    running, launcher = launching_env(env, "reaper")
    strip = build(config, surface.strips[0], running, {})
    strip.update(state())
    press_select(strip)
    assert launcher.spawned == []

    idle, launcher = launching_env(env, "explorer.exe", "steamwebhelper")
    strip = build(config, surface.strips[1], idle, {})
    strip.update(state())
    press_select(strip)
    assert len(launcher.spawned) == 1


def test_mute_flashes_as_behavior_says_unless_the_strip_has_its_own() -> None:
    plain = AppsStripConfig(type="apps", match=BROWSERS, label="Browser")
    own = AppsStripConfig(type="apps", match=BROWSERS, label="Browser", mute_led="on")
    assert look_of(plain, mute_led="flash").muted_led == Led.FLASH
    assert look_of(own, mute_led="flash").muted_led == Led.ON
    assert look_of(plain).muted_led == Led.ON


# -- through a loudness filter --------------------------------------------------------------------------------------


class Filters:
    """The loudness filters as the strip sees them: one runs for the channel `ID.id`."""

    def __init__(self) -> None:
        self.on = True
        self.toggled = 0

    def runs(self, channel: str) -> bool:
        return channel == ID.id

    def is_on(self, channel: str) -> bool:
        return self.on

    def toggle(self, channel: str) -> None:
        self.toggled += 1
        self.on = not self.on

    def profile(self, channel: str) -> str:
        return "movies"

    def next_profile(self, channel: str) -> str:
        return "speech"


async def test_through_the_loudness_filter_the_fader_sets_the_volume_after_it(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    env.commands.loudness = Filters()  # type: ignore[assignment]
    strip = group(surface, env)
    strip.loudness = ID.id
    sink = sink_name(ID.id)
    output = replace(stream(50, "pipewire", "pipewire", volume=100), sink="speaker", loudness=ID.id)

    first = replace(state(replace(stream(1, volume=40), sink="speaker")), filters=(output,))
    strip.update(first)
    await settle()
    # the first time, the filter plays as loud as the browser did; the browser goes through it at 100 %, raised only
    # once a state shows it in the filter: the sound server links it a moment after the move, and at 100 % on the
    # speaker meanwhile it would be louder
    assert backend.calls == [("set_stream_volume", 50, 40), ("move_stream", 1, sink)]
    backend.calls.clear()
    strip.update(replace(first, streams=(replace(stream(1, volume=40), sink=sink),)))
    await settle()
    assert backend.calls == [("set_stream_volume", 1, 100)]
    # before the fader, the meter shows the browser as it plays; after it, what comes out of the filter
    assert strip.meter_targets(first) == {CaptureTarget("1", monitor=False)}
    strip.look = replace(strip.look, meter_point="post_fader")
    assert strip.meter_targets(first) == {CaptureTarget("50", monitor=False)}
    strip.look = replace(strip.look, meter_point="pre_fader")

    # something else moved it away before a state showed it in the filter (the daemon's repair of a boost, with a
    # state from before the move): it goes back in
    backend.calls.clear()
    strip.update(replace(state(replace(stream(1, volume=100), sink="boost")), filters=(replace(output, volume=40),)))
    await settle()
    assert backend.calls == [("move_stream", 1, sink)]

    backend.calls.clear()
    through = replace(state(replace(stream(1, volume=100), sink=sink)), filters=(replace(output, volume=40),))
    strip.update(through)
    strip.on_fader(0.6)
    await settle()
    # nothing moves again, and the fader sets the filter's stream, not the browser's
    assert backend.calls == [("set_stream_volume", 50, 60)]
    assert surface.strips[0].text == ["Browser", "60%"]
    # a muted filter silences the meter of the browser before it too
    muted = replace(through, filters=(replace(output, volume=60, muted=True),))
    assert strip.target_gain(CaptureTarget("1", monitor=False), muted) == 0.0
    assert strip.target_gain(CaptureTarget("1", monitor=False), through) == 1.0


async def test_through_the_loudness_filter_a_group_lit_when_idle_keeps_its_fader(
    surface: RecordingSurface, env: StripEnv
) -> None:
    env.commands.loudness = Filters()  # type: ignore[assignment]
    config = AppsStripConfig(type="apps", match=("mumble",), label="VoIP", color="yellow", lit_when_idle=True)
    strip = build(config, surface.strips[0], env, {})
    assert isinstance(strip, AppGroupStrip)
    strip.loudness = ID.id
    output = replace(stream(50, "pipewire", "pipewire", volume=70), sink="speaker", loudness=ID.id)
    mumble = replace(stream(1, "Mumble", "mumble", volume=100), sink=sink_name(ID.id))
    strip.update(replace(state(mumble), filters=(output,)))
    # Mumble quits, the filter runs on, the slot still shows the channel
    strip.update(replace(state(), filters=(output,)))
    await surface.settled()
    assert surface.strips[0].text == ["VoIP", "70%"]
    assert surface.faders(0)[-1] == protocol.fader_value(0.7)


async def test_turning_the_loudness_filter_on_names_its_profile(surface: RecordingSurface, env: StripEnv) -> None:
    env.commands.loudness = Filters()  # type: ignore[assignment]
    strip = group(surface, env)
    strip.loudness = ID.id
    strip.do("loudness")
    # off: nothing to name
    assert strip.notice is None
    strip.do("loudness")
    assert strip.notice == "movies"
    assert strip.action_lit("loudness_profile", state())
    strip.close()


async def test_a_group_stays_while_its_channel_is_present(surface: RecordingSurface, env: StripEnv) -> None:
    present = {ID.id}
    env = replace(env, present=lambda channel: channel in present)
    config = AppsStripConfig(type="apps", match=BROWSERS, label="Browser", color="yellow")
    strip = build(config, surface.strips[0], env, {})
    assert isinstance(strip, AppGroupStrip)
    strip.update(state(stream(1, "Firefox", "firefox", volume=40)))
    # the video ended; the channel is still present (absent_after, a window on a screen): the slot keeps it, so does
    # the strip
    strip.update(state())
    assert strip.active
    assert surface.strips[0].text == ["Browser", "40%"]
    # its media player closed (the window of the video): the channel still holds it
    strip.release()
    assert strip.active
    # absent: idle
    present.clear()
    strip.update(state())
    assert not strip.active


async def test_a_stream_the_loudness_filter_did_not_take_plays_at_the_strips_volume_and_tries_again(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    env.commands.loudness = Filters()  # type: ignore[assignment]
    strip = group(surface, env)
    strip.loudness = ID.id
    sink = sink_name(ID.id)
    output = replace(stream(50, "pipewire", "pipewire", volume=40), sink="speaker", loudness=ID.id)
    strip.group_volume = 40
    # the sound server restarted: the browser is back on the speaker at the 100 % it had in the filter, and the filter
    # is not ready for it yet
    backend.failing.add("move_stream")
    strip.update(replace(state(replace(stream(1, volume=100), sink="speaker")), filters=(output,)))
    await settle()
    # not 20 dB louder meanwhile: the volume of the strip
    assert backend.calls == [("move_stream", 1, sink), ("set_stream_volume", 1, 40)]
    # a state meanwhile doesn't try again before its time
    backend.calls.clear()
    strip.update(replace(state(replace(stream(1, volume=40), sink="speaker")), filters=(output,)))
    await settle()
    assert backend.calls == []

    backend.calls.clear()
    backend.failing.clear()
    await asyncio.sleep(MOVE_RETRY)
    await settle()
    # again, by itself, without a new state; 100 % once it is in
    assert backend.calls == [("move_stream", 1, sink)]
    strip.update(replace(state(replace(stream(1, volume=40), sink=sink)), filters=(output,)))
    await settle()
    assert backend.calls[1:] == [("set_stream_volume", 1, 100)]


async def test_the_streams_bound_for_the_loudness_filter_are_the_strips_while_its_filter_plays(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    # the repair of a boost leaves them alone (`reconcile.Wanted.filtered`): it sees a state before the strip does
    filters = Filters()
    env.commands.loudness = filters  # type: ignore[assignment]
    strip = group(surface, env)
    strip.loudness = ID.id
    output = replace(stream(50, "pipewire", "pipewire", volume=40), sink="speaker", loudness=ID.id)
    on_speaker = replace(stream(1, volume=100), sink="speaker")
    assert strip.filter_bound(state(on_speaker)) == frozenset()  # no filter plays yet
    playing = replace(state(on_speaker), filters=(output,))
    assert strip.filter_bound(playing) == {1}
    # one that gave up stays out of the filter: the repair may move it
    backend.failing.add("move_stream")
    strip.update(playing)
    for _ in range(MOVE_TRIES):
        await asyncio.sleep(MOVE_RETRY)
        await settle()
    assert strip.filter_bound(playing) == frozenset()


async def test_through_the_loudness_filter_all_streams_muted_elsewhere_mute_the_strip_and_mute_unmutes_them(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    env.commands.loudness = Filters()  # type: ignore[assignment]
    strip = group(surface, env)
    strip.loudness = ID.id
    sink = sink_name(ID.id)
    output = replace(stream(50, "pipewire", "pipewire", volume=40), sink="speaker", loudness=ID.id)
    strip.group_volume = 40

    # one of two applications muted in a mixer: the strip is not muted
    strip.update(
        replace(
            state(
                replace(stream(1, volume=100, muted=True), sink=sink),
                replace(stream(2, "Firefox", "firefox"), sink=sink),
            ),
            filters=(output,),
        )
    )
    await settle()
    assert surface.strips[0].leds[Button.MUTE] == Led.OFF

    # both: it is, though the filter's output plays
    both = replace(
        state(
            replace(stream(1, volume=100, muted=True), sink=sink),
            replace(stream(2, "Firefox", "firefox", muted=True), sink=sink),
        ),
        filters=(output,),
    )
    strip.update(both)
    backend.calls.clear()
    assert surface.strips[0].leds[Button.MUTE] == Led.ON
    # Mute unmutes what was muted: the streams and the filter, so the sound comes back
    strip.on_button(Button.MUTE, True)
    await settle()
    assert sorted(backend.calls) == [
        ("set_stream_mute", 1, False),
        ("set_stream_mute", 2, False),
        ("set_stream_mute", 50, False),
    ]

    # muted by the strip: only the filter's output, the streams keep what they had
    backend.calls.clear()
    strip.update(
        replace(
            state(replace(stream(1, volume=100), sink=sink), replace(stream(2, "Firefox", "firefox"), sink=sink)),
            filters=(output,),
        )
    )
    strip.on_button(Button.MUTE, True)
    await settle()
    assert backend.calls == [("set_stream_mute", 50, True)]


async def test_a_stream_keeps_its_own_mute_when_it_moves_into_the_loudness_filter(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    env.commands.loudness = Filters()  # type: ignore[assignment]
    strip = group(surface, env)
    strip.loudness = ID.id
    sink = sink_name(ID.id)
    output = replace(stream(50, "pipewire", "pipewire", volume=40), sink="speaker", loudness=ID.id)
    strip.group_volume = 40
    strip.update(
        replace(
            state(
                replace(stream(1, volume=100, muted=True), sink="speaker"),
                replace(stream(2, "Firefox", "firefox"), sink="speaker"),
            ),
            filters=(output,),
        )
    )
    await settle()
    assert ("move_stream", 1, sink) in backend.calls
    assert not [call for call in backend.calls if call[0] == "set_stream_mute"]


async def test_a_stream_the_strip_muted_before_the_filter_started_plays_into_the_muted_filter_unmuted(
    surface: RecordingSurface, env: StripEnv, backend: FakeBackend
) -> None:
    strip = group(surface, env)
    # without the filter: Mute mutes the stream
    strip.update(state(stream(1, volume=40)))
    strip.update(state(stream(1, volume=40, muted=True)))
    assert strip._muted
    env.commands.loudness = Filters()  # type: ignore[assignment]
    strip.loudness = ID.id
    output = replace(stream(50, "pipewire", "pipewire", volume=100), sink="speaker", loudness=ID.id)
    backend.calls.clear()
    strip.update(replace(state(replace(stream(1, volume=40, muted=True), sink="speaker")), filters=(output,)))
    await settle()
    # the filter's output carries the Mute now, not the stream as well, once it is in the filter
    assert ("set_stream_mute", 50, True) in backend.calls
    assert ("set_stream_mute", 1, False) not in backend.calls
    sink = sink_name(ID.id)
    strip.update(replace(state(replace(stream(1, volume=40, muted=True), sink=sink)), filters=(output,)))
    await settle()
    assert ("set_stream_mute", 1, False) in backend.calls
