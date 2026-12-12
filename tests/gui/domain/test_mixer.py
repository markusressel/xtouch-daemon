from typing import Any

from tests.support.gui import strip_state
from xtouch_daemon.audio.model import AudioState, Capture, Card, Device, Direction, Port, Profile, Stream
from xtouch_daemon.gui.domain.mixer import (
    DaemonView,
    Section,
    card_rows,
    daemon_view,
    mixer_strips,
    section_items,
    surface_strips,
    volume_text,
)
from xtouch_daemon.live.messages import ChannelView, SlotsState, SlotView, Snapshot

PHONES = "alsa_output.pci.analog-stereo"
BUDS = "bluez_output.buds"
AUDIO = AudioState(
    outputs=(
        Device(
            PHONES,
            "Phones",
            Direction.OUTPUT,
            64,
            False,
            True,
            ports=(
                Port("headphones", "Headphones", True),
                Port("lineout", "Line Out", None),
                Port("spdif", "Digital", False),
            ),
            port="headphones",
        ),
        Device(BUDS, "Buds", Direction.OUTPUT, 40, True, False),
    ),
    streams=(
        Stream(7, "Firefox", "firefox", 72, False, False, 0.0, sink="xtouch_loudness_browser", media="YouTube"),
        Stream(8, "Spotify", "spotify", 90, False, False, 0.0, sink=BUDS),
        Stream(9, "Telegram", "telegram", 100, False, False, sink=PHONES, event=True),
    ),
    default_output=PHONES,
)
DAEMON = DaemonView(
    channels=(
        ChannelView(
            "main", ("Phones", "Buds"), ("Phones",), "Phones", kind="output", color="cyan", volume=64, devices=(PHONES,)
        ),
        ChannelView(
            "browser",
            kind="apps",
            label="Browser",
            color="blue",
            volume=72,
            streams=(7,),
            loudness=True,
            loudness_profile="movies",
        ),
        ChannelView("lights", kind="homeassistant"),
    ),
    shown={"main": 1, "app:Spotify": 4},
    strips=(strip_state(color="cyan"), strip_state(), strip_state(), strip_state(color="green")),
    acts=True,
    mixes=True,
)


def strips(
    daemon: DaemonView | None = None, hidden: frozenset[Section] = frozenset(), expanded: frozenset[str] = frozenset()
) -> dict[str, dict[str, Any]]:
    return dict(mixer_strips(AUDIO, daemon, hidden, expanded))


def test_without_a_daemon_the_sound_server_shows_in_its_sections_and_notifications_stay_out():
    shown = strips()

    assert list(shown) == [
        "h:playback",
        "s:7",
        "s:8",
        "h:recording",
        "h:outputs",
        f"o:{PHONES}",
        f"o:{BUDS}",
        "h:inputs",
    ]
    assert shown["h:recording"]["empty"] == "Nothing records"
    assert (shown["s:8"]["color"], shown["s:8"]["channel"], shown["s:8"]["strip"]) == ("cyan", "", 0)


def test_a_stream_in_a_loudness_filter_cant_move_and_a_free_one_can():
    shown = strips()
    filtered, free = shown["s:7"], shown["s:8"]

    assert (filtered["drag"], filtered["targets"], filtered["targetText"]) == ("", [], "Even loudness")
    assert "browser" in filtered["targetTip"]
    assert free["drag"] == "stream"
    assert free["targetText"] == "Buds"


def test_an_output_offers_the_ports_that_may_be_plugged_in_and_takes_drops_of_streams():
    phones = strips()[f"o:{PHONES}"]

    assert [port["text"] for port in phones["ports"]] == ["Headphones", "Line Out"]
    assert (phones["isDefault"], phones["drop"]) == (True, "stream")


def test_the_daemon_adds_its_channels_their_colors_and_the_strips_that_show_them():
    shown = strips(DAEMON)

    assert list(shown)[:3] == ["h:channels", "c:main", "c:browser"]  # Home Assistant's channel has no volume
    main = shown["c:main"]
    assert [(c["value"], c["checked"], c["enabled"]) for c in main["choices"]] == [
        ("Phones", True, True),
        ("Buds", False, False),
    ]
    assert (main["strip"], main["stripColor"], main["detail"]) == (1, "cyan", "Phones")
    browser = shown["c:browser"]
    assert (browser["hasLoudness"], browser["loudness"], browser["loudnessProfile"]) == (True, True, "movies")
    # the stream of a channel takes its color; a member of a pool shows on its strip
    assert (shown["s:7"]["color"], shown["s:7"]["channel"]) == ("blue", "browser")
    assert (shown["s:8"]["strip"], shown["s:8"]["stripColor"]) == (4, "green")
    assert shown[f"o:{PHONES}"]["strip"] == 1


def test_an_older_daemon_shows_its_channels_as_the_control_surface_does_without_a_fader():
    # a daemon of before `mix`: ids and choices only, so no volume to show (not 0 %), no idle
    old = DaemonView(
        channels=(
            ChannelView("main_output", ("Phones", "Buds"), ("Phones",), "Phones"),
            ChannelView("browser"),
            ChannelView("lights"),
        ),
        shown={"main_output": 1, "browser": 2},
        strips=(strip_state(text=("Phones", "60%"), color="cyan"), strip_state(text=("Browser", "51%"), color="blue")),
        acts=True,
    )

    shown = strips(old)

    assert [key for key in shown if key.startswith("c:")] == ["c:main_output", "c:browser"]
    main = shown["c:main_output"]
    assert (main["title"], main["detail"], main["color"], main["hasVolume"]) == ("Phones", "60%", "cyan", False)
    assert main["note"]
    assert main["choices"][0]["enabled"]
    assert (shown["c:browser"]["title"], shown["c:browser"]["strip"]) == ("Browser", 2)


def test_hidden_sections_are_left_out_and_the_toolbar_says_what_it_would_show():
    shown = strips(DAEMON, frozenset({Section.PLAYBACK, Section.CHANNELS}))

    assert not any(key.startswith(("s:", "c:", "h:playback")) for key in shown)
    items = {item["value"]: item for item in section_items(AUDIO, None, frozenset({Section.PLAYBACK}))}
    assert (items["playback"]["checked"], items["playback"]["count"]) == (False, 2)
    assert items["playback"]["tip"].startswith("Show")
    assert items["channels"]["visible"] is False


def test_the_view_of_the_daemon_comes_from_its_snapshot():
    slots = SlotsState(
        "normal",
        None,
        (SlotView(2, 0, "main", None, None, ()), SlotView(3, 0, None, "auto", "app:Spotify", ())),
        (),
        {},
    )
    snapshot = Snapshot(
        "x",
        True,
        True,
        None,
        (strip_state(), strip_state(color="red"), strip_state()),
        slots=slots,
        features=("act",),
        channels=DAEMON.channels,
    )

    view = daemon_view(snapshot)

    assert view is not None
    assert (view.shown, view.acts) == ({"main": 2, "app:Spotify": 3}, True)
    tiles = [(tile["number"], tile["key"]) for tile in surface_strips(view, AUDIO)]
    assert tiles == [(1, ""), (2, "c:main"), (3, "s:8")]
    assert daemon_view(None) is None


def test_a_volume_reads_in_percent_and_decibels():
    assert volume_text(100) == "100 % · 0.0 dB"
    assert volume_text(50) == "50 % · -18.1 dB"
    assert volume_text(0) == "0 % · -∞ dB"


def test_the_dropdown_of_a_row_is_where_it_plays_to_or_the_choice_of_its_channel():
    shown = strips(DAEMON, expanded=frozenset({"s:8"}))

    main, spotify, filtered = shown["c:main"], shown["s:8"], shown["s:7"]
    assert (main["routeControl"], main["routeIndex"], main["routeEnabled"]) == ("choose", 0, True)
    assert [item["text"] for item in spotify["routeItems"]] == ["Phones", "Buds"]
    assert (spotify["routeControl"], spotify["routeIndex"], spotify["expanded"]) == ("target", 1, True)
    # a stream in a loudness filter shows where it is, and can't move
    assert (filtered["routeItems"], filtered["routeEnabled"]) == ([{"value": "", "text": "Even loudness"}], False)
    assert (shown[f"o:{BUDS}"]["muteTip"], shown[f"o:{PHONES}"]["muteTip"]) == ("Muted: click to unmute", "Mute")


def test_a_recording_records_an_input_or_what_an_output_plays():
    audio = AudioState(
        outputs=AUDIO.outputs,
        inputs=(Device("mic", "Microphone", Direction.INPUT, 100, False, True, card="onboard"),),
        captures=(
            Capture(3, "OBS", "obs", "mic", Direction.INPUT, False),
            Capture(4, "OBS", "obs", PHONES, Direction.OUTPUT, False),
        ),
        cards=(Card("onboard", "duplex", (Profile("duplex", "Duplex"), Profile("hdmi", "HDMI", available=False))),),
        default_input="mic",
    )

    shown = dict(mixer_strips(audio, None))

    assert (shown["r:3"]["targetText"], shown["r:3"]["isInput"]) == ("Microphone", True)
    assert shown["r:4"]["targetText"] == "What Phones plays"
    assert shown["i:mic"]["defaultTip"] == "The default: new sound goes here"
    assert [profile["text"] for profile in shown["i:mic"]["profiles"]] == ["Duplex", "HDMI (unavailable)"]
    ((key, card),) = card_rows(audio)
    assert (key, card["profile"]) == ("k:onboard", 0)


def test_a_slot_of_an_output_on_the_control_surface_finds_its_row():
    view = DaemonView(
        channels=(), shown={f"device:{PHONES}": 1, "device:gone": 2}, strips=(strip_state(), strip_state())
    )

    assert [tile["key"] for tile in surface_strips(view, AUDIO)] == [f"o:{PHONES}", ""]
