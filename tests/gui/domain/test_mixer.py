from dataclasses import replace
from typing import Any

from tests.support.gui import strip_state
from xtouch_daemon.audio.model import AudioFormat, AudioState, Capture, Card, Device, Direction, Port, Profile, Stream
from xtouch_daemon.gui.domain.mixer import (
    IDLE_NOTE,
    OLD_CUSTOM_NOTE,
    DaemonView,
    Section,
    app_title,
    carry_expanded,
    channel_volumes,
    custom_text,
    daemon_view,
    decibel_text,
    format_text,
    mixer_strips,
    position_name,
    volume_maximum,
    volume_text,
)
from xtouch_daemon.gui.domain.mixer_holds import Held
from xtouch_daemon.gui.domain.mixer_writes import FOLLOW_DEFAULT
from xtouch_daemon.live.messages import ChannelView, KnownDevice, SlotsState, SlotView, Snapshot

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
    daemon: DaemonView | None = None,
    collapsed: frozenset[Section] = frozenset(),
    expanded: frozenset[str] = frozenset(),
    wanted: dict[str, tuple[int | None, bool | None]] | None = None,
) -> dict[str, dict[str, Any]]:
    return dict(mixer_strips(AUDIO, daemon, collapsed, expanded, wanted=wanted))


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
        "h:cards",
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

    assert [key for key in shown if key.startswith("c:")] == ["c:main", "c:browser"]  # Home Assistant's has no volume
    main = shown["c:main"]
    assert [(c["value"], c["checked"], c["enabled"]) for c in main["choices"]] == [
        ("Phones", True, True),
        ("Buds", False, False),
    ]
    assert (main["strip"], main["stripColor"], main["detail"]) == (1, "cyan", "Phones")
    # long labels name the channel and its choices; the value to choose stays the label
    named = replace(DAEMON.channels[0], channel_long_label="Main output", choice_long_labels=("Headphones", ""))
    main = strips(replace(DAEMON, channels=(named, *DAEMON.channels[1:])))["c:main"]
    assert (main["title"], main["subtitle"]) == ("Main output", "Headphones")
    assert [(c["value"], c["text"]) for c in main["choices"]] == [("Phones", "Headphones"), ("Buds", "Buds")]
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


def test_with_channels_their_rows_stand_under_them_and_the_rest_under_other():
    audio = replace(AUDIO, captures=(Capture(3, "Firefox", "firefox", "mic", Direction.INPUT, False, media="Call"),))
    held = Held("Brave", Stream(5, "Brave", "brave", 60, False, False, media="Playback"), True, 0.0, 300.0)

    shown = dict(mixer_strips(audio, DAEMON, held=(held,), homes={"Brave": "browser"}))

    assert list(shown) == [
        "h:channels",
        "c:main",
        f"o:{PHONES}",
        "c:browser",
        "s:7",
        "a:Brave",  # held: it stays with the channel that had it
        "r:3",  # recordings go with the playback of their application, after it
        "h:playback",
        "s:8",
        "h:outputs",  # no other recording and no other input: no sections for them
        f"o:{BUDS}",
        "h:cards",  # the sound cards last, after the channels too
    ]
    assert [shown[key]["tree"] for key in ("c:browser", "s:7", "a:Brave", "r:3")] == [
        "parent",
        "child",
        "child",
        "last",
    ]
    assert (shown["r:3"]["subtitle"], shown["r:3"]["color"]) == ("Recording · Call", "blue")
    # a stream named as its kind (Brave's "Playback") says it once
    assert shown["a:Brave"]["subtitle"] == "Playback"
    # Playback stays without rows, or the list would jump with each start and stop
    silent = dict(mixer_strips(replace(audio, streams=audio.streams[:1]), DAEMON))
    assert (silent["h:playback"]["title"], silent["h:playback"]["empty"]) == ("Playback", "Nothing else plays")
    assert shown["h:outputs"]["title"] == "Other outputs"
    # no channel holds them: Spotify, which a pool shows on a strip, in the color of its section; Buds grey
    assert (shown["s:8"]["color"], shown[f"o:{BUDS}"]["color"]) == ("cyan", "")

    folded = dict(mixer_strips(audio, DAEMON, folded=frozenset({"browser"})))
    assert "s:7" not in folded
    assert (folded["c:browser"]["folded"], folded["c:browser"]["children"], folded["c:browser"]["tree"]) == (
        True,
        2,
        "",
    )


def test_a_channel_with_choices_has_a_row_per_choice_the_active_one_with_its_output():
    main = replace(
        DAEMON.channels[0],
        choices=("Phones", "Speaker", "Liberty", "Buds"),
        available=("Phones", "Speaker", "Buds"),
        name="Main",
        label="Phones",
        choice_devices=(PHONES, "", "", BUDS),
        choice_patterns=(PHONES, "alsa_output.pci.iec958-stereo", "Liberty*", "bluez_output.*"),
    )
    # the daemon remembers the digital output of the card, with the volume it had when the card left its profile
    digital = KnownDevice("alsa_output.pci.iec958-stereo", "Digital", "output", "card", "iec958", 1.0, 35, False)
    daemon = replace(DAEMON, channels=(main, *DAEMON.channels[1:]), known=(digital,))

    shown = strips(daemon)

    # a row per choice, keyed by the choice: it stays in place when the channel switches
    phones, speaker, liberty, buds = (shown[f"x:main:{label}"] for label in ("Phones", "Speaker", "Liberty", "Buds"))
    assert list(shown)[1:6] == ["c:main", "x:main:Phones", "x:main:Speaker", "x:main:Liberty", "x:main:Buds"]
    assert (shown["c:main"]["title"], shown["c:main"]["subtitle"]) == ("Main", "Phones")
    # the chosen one, and Buds that are there: the rows of their outputs, live
    assert (phones["subtitle"], phones["device"], phones["look"], phones["isDefault"]) == (
        "Active · Phones",
        f"o:{PHONES}",
        "active",
        True,
    )
    assert (buds["subtitle"], buds["volume"], buds["look"], buds["canChoose"]) == (
        "Not active · Buds",
        40,
        "inactive",
        True,
    )
    # Speaker is a profile switch away: the volume it had, for a change that waits for it
    assert (speaker["subtitle"], speaker["volume"], speaker["hasVolume"], speaker["look"]) == (
        "Not active · Digital",
        35,
        True,
        "inactive",
    )
    assert speaker["device"] == ""
    assert strips(daemon, wanted={"x:main:Speaker": (20, None)})["x:main:Speaker"]["volume"] == 20
    # Liberty isn't connected: out of reach
    assert (liberty["look"], liberty["hasVolume"], liberty["canDefault"]) == ("unavailable", False, False)
    assert liberty["note"] == "Liberty isn't connected"
    assert "h:outputs" not in shown  # Buds is a choice of Main: no Other outputs


def test_two_choices_that_are_ports_of_one_output_show_the_volume_of_the_port_that_plays():
    main = replace(
        DAEMON.channels[0],
        choices=("Phones", "Line"),
        available=("Phones", "Line"),
        name="Main",
        choice_devices=(PHONES, PHONES),
        choice_ports=("headphones", "lineout"),
    )

    shown = strips(replace(DAEMON, channels=(main,)))

    phones, line = shown["x:main:Phones"], shown["x:main:Line"]
    assert (phones["isDefault"], phones["volume"], phones["device"]) == (True, 64, f"o:{PHONES}")
    # its check switches to it; its volume shows once it plays
    assert (line["isDefault"], line["canChoose"], line["hasVolume"], line["device"]) == (False, True, False, "")
    assert (line["subtitle"], line["look"]) == ("Not active · Phones", "inactive")


def test_a_switch_of_a_channel_keeps_its_rows_in_place_through_every_step():
    digital = "alsa_output.pci.iec958-stereo"
    main = replace(
        DAEMON.channels[0],
        choices=("Phones", "Speaker"),
        available=("Phones", "Speaker"),
        name="Main",
        choice_patterns=(PHONES, digital),
    )
    speaker = Device(digital, "Digital", Direction.OUTPUT, 30, False, True)
    on_speaker = replace(AUDIO, outputs=(speaker, AUDIO.outputs[1]), default_output=digital)
    # what a switch from Speaker to Phones sends: the choice, the card's profile (one sink goes, the other comes),
    # then the device the channel controls and the default
    steps = [
        (on_speaker, replace(main, choice="Speaker", devices=(digital,), choice_devices=("", digital))),
        (on_speaker, replace(main, choice="Phones", choosing=True, devices=(digital,), choice_devices=("", digital))),
        (
            replace(on_speaker, outputs=(AUDIO.outputs[1],)),
            replace(main, choice="Phones", choosing=True, devices=(), choice_devices=("", "")),
        ),
        # the new sink comes a moment before the daemon names it: it is Phones already, not under Other outputs
        (AUDIO, replace(main, choice="Phones", choosing=True, devices=(), choice_devices=("", ""))),
        (AUDIO, replace(main, choice="Phones", choosing=True, devices=(), choice_devices=(PHONES, ""))),
        (AUDIO, replace(main, choice="Phones", devices=(PHONES,), choice_devices=(PHONES, ""))),
    ]
    keys = []
    for audio, channel in steps:
        rows = dict(mixer_strips(audio, replace(DAEMON, channels=(channel, *DAEMON.channels[1:]))))
        keys.append([key for key in rows if key.startswith("x:main:")])
        assert rows["c:main"]["children"] == 2
        assert not {f"o:{PHONES}", f"o:{digital}"} & rows.keys()

    assert all(each == ["x:main:Phones", "x:main:Speaker"] for each in keys)


def test_a_channel_of_one_device_is_a_single_row_with_what_the_device_can_do():
    out = ChannelView(
        "out", kind="output", volume=64, devices=(PHONES,), max_volume=120, channel_long_label="Main output"
    )
    daemon = replace(DAEMON, channels=(out, DAEMON.channels[1]), shown={"out": 8, "app:Spotify": 1})

    shown = strips(daemon)

    assert list(shown)[:4] == ["h:channels", f"o:{PHONES}", "c:browser", "s:7"]
    row = shown[f"o:{PHONES}"]
    assert (row["title"], row["subtitle"]) == ("Main output", "Phones · Default · Headphones")
    assert (row["strip"], row["tree"], row["children"], row["color"]) == (8, "", 0, "white")
    assert (row["isDefault"], row["drop"], len(row["ports"]), row["maxVolume"]) == (True, "stream", 2, 120)
    assert shown["h:channels"]["count"] == 2
    # the bars of the channel after it have a scale of their own
    assert (row["scaleEnd"], shown["c:browser"]["scaleEnd"]) == (120, 150)
    # without its device there is no row to merge with
    gone = strips(replace(daemon, channels=(replace(out, volume=None, devices=()),)))
    assert gone["c:out"]["note"] == IDLE_NOTE


def test_without_a_control_surface_the_rows_have_no_numbers_and_nothing_is_other_or_grey():
    shown = strips(replace(DAEMON, connected=False))

    assert {row["strip"] for row in shown.values()} == {0}
    assert (shown["s:8"]["color"], shown[f"o:{BUDS}"]["color"]) == ("cyan", "blue")
    assert shown["h:outputs"]["title"] == "Outputs"
    assert "grey" in strips(DAEMON)["h:playback"]["tip"]
    assert "grey" not in shown["h:playback"]["tip"]


def test_a_program_that_plays_through_alsa_has_its_own_name():
    assert app_title("PipeWire ALSA [voxtype-onnx]") == "voxtype-onnx"
    assert app_title("ALSA plug-in [mpv]") == "mpv"
    assert app_title("Firefox [beta]") == "Firefox [beta]"


def test_a_channel_looks_active_while_it_is_in_use_not_while_it_is_there():
    mic = Device("alsa_input.mic", "Mic", Direction.INPUT, 100, False, False)
    channels = (
        replace(DAEMON.channels[0], devices=(BUDS,)),  # nothing plays to Buds (Spotify is another channel's)
        DAEMON.channels[1],
        ChannelView("voip", kind="apps", label="VoIP", volume=80),  # nothing plays
        ChannelView("mic", kind="input", label="Mic", volume=100, devices=(mic.name,)),
    )
    keys = ("c:main", "c:browser", "c:voip", f"i:{mic.name}")  # the row of the microphone is its channel
    audio = replace(AUDIO, inputs=(mic,), default_input=mic.name)
    daemon = replace(DAEMON, channels=channels)

    def looks(audio: AudioState) -> list[str]:
        shown = dict(mixer_strips(audio, daemon))
        return [shown[key]["look"] for key in keys]

    # the default input that nothing records is inactive; Firefox plays through the browser channel
    assert looks(audio) == ["inactive", "active", "inactive", "inactive"]
    recording = replace(audio, inputs=(replace(mic, running=True),), default_output=BUDS)
    assert looks(recording) == ["active", "active", "inactive", "active"]


def test_a_custom_channel_is_a_channel_without_rows_that_says_why_it_cant_be_set():
    screen = ChannelView("screen", kind="custom", label="Left")
    old = dict(mixer_strips(AUDIO, replace(DAEMON, channels=(screen,))))["c:screen"]
    absent = dict(mixer_strips(AUDIO, replace(DAEMON, channels=(screen,), customs=True)))["c:screen"]

    assert (old["hasVolume"], old["note"], old["children"], old["level"]) == (False, OLD_CUSTOM_NOTE, 0, -1.0)
    assert (absent["note"], absent["look"]) == (IDLE_NOTE, "inactive")
    # an older daemon tells no format: its bar writes the value it tells, never decibels
    told = replace(screen, value=0.5, value_min=0.3, value_max=1.0, value_text="50%")
    row = dict(mixer_strips(AUDIO, replace(DAEMON, channels=(told,), customs=True)))["c:screen"]
    assert custom_text(80.0, row) == "50%"


def test_a_row_names_its_channel_with_its_rows_and_where_it_plays():
    shown = strips(DAEMON)

    assert shown["c:main"]["links"] == [f"o:{PHONES}"]
    assert shown[f"o:{PHONES}"]["links"] == ["c:main"]
    assert shown["s:7"]["links"] == ["c:browser"]  # in a loudness filter: the daemon routes it
    assert shown["s:8"]["links"] == [f"o:{BUDS}"]
    assert shown[f"o:{BUDS}"]["links"] == ["s:8"]


def test_a_folded_section_keeps_its_heading_with_its_count_and_a_summary():
    shown = strips(None, frozenset({Section.PLAYBACK, Section.OUTPUTS}))

    assert not any(key.startswith(("s:", "o:")) for key in shown)
    playback, outputs = shown["h:playback"], shown["h:outputs"]
    assert (playback["collapsed"], playback["count"], playback["summary"]) == (True, 2, "Firefox, Spotify")
    assert outputs["summary"] == "Default: Phones"
    assert (shown["h:inputs"]["collapsed"], shown["h:inputs"]["summary"]) == (False, "")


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
    # the rows that a strip shows have its number and the color of its LCD
    shown = dict(mixer_strips(AUDIO, view))
    assert (shown["c:main"]["strip"], shown["c:main"]["stripColor"], shown["s:8"]["strip"]) == (2, "red", 3)
    assert daemon_view(None) is None


def test_a_volume_reads_in_percent_and_decibels():
    assert volume_text(100) == "100 % · 0.0 dB"
    assert volume_text(50) == "50 % · −18.1 dB"
    assert volume_text(0) == "0 % · −∞ dB"
    assert [decibel_text(v) for v in (150, 99.99, 0)] == ["+10.6 dB", "0.0 dB", "−∞ dB"]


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


def test_the_sound_cards_are_the_last_section_set_apart_a_row_per_card_with_its_profiles():
    audio = AudioState(
        inputs=(Device("mic", "Microphone", Direction.INPUT, 100, False, True, card="onboard"),),
        cards=(
            Card("onboard", "duplex", (Profile("duplex", "Duplex"), Profile("hdmi", "HDMI", available=False))),
            Card("gpu", "off", (Profile("off", "Off"),), description="Graphics card"),
            Card("buds", "a2dp", (Profile("a2dp", "A2DP"),), description="Buds"),
        ),
        outputs=(Device("bluez", "Buds", Direction.OUTPUT, 50, False, True, card="buds"),),
    )

    rows = mixer_strips(audio, DaemonView(), frozenset({Section.PLAYBACK}))
    shown = dict(rows)

    assert [key for key, _ in rows][-4:] == ["h:cards", "k:buds", "k:gpu", "k:onboard"]
    assert (shown["h:cards"]["apart"], shown["h:cards"]["count"], shown["h:inputs"]["apart"]) == (True, 3, False)
    # a device named as its card: by what it is, not the title again
    assert shown["k:buds"]["subtitle"] == "Output"
    onboard, gpu = shown["k:onboard"], shown["k:gpu"]
    assert (onboard["card"], onboard["subtitle"], onboard["profile"]) == (True, "Microphone", 0)
    assert [profile["text"] for profile in onboard["profiles"]] == ["Duplex", "HDMI (unavailable)"]
    assert (gpu["title"], gpu["subtitle"]) == ("Graphics card", "No output or input in this profile")
    folded = dict(mixer_strips(audio, None, frozenset({Section.CARDS})))
    assert "k:onboard" not in folded
    assert folded["h:cards"]["summary"] == "Buds, Graphics card, onboard"


def test_the_sound_cards_go_built_in_usb_bluetooth_by_title_whatever_order_the_sound_server_tells():
    cards = (
        Card("bluez_card.7C_E9", "a2dp", description="soundcore Liberty"),
        Card("alsa_card.usb-SEEED_ReSpeaker", "pro", description="ReSpeaker"),
        Card("virtual", "on", description="A virtual card"),
        Card("alsa_card.pci-0000_11_00.4", "iec958", description="Starship"),
        Card("alsa_card.usb-Focusrite", "pro", description="focusrite"),
    )

    rows = mixer_strips(AudioState(cards=cards), None)

    assert [key for key, _ in rows if key.startswith("k:")] == [
        "k:alsa_card.pci-0000_11_00.4",
        "k:alsa_card.usb-Focusrite",
        "k:alsa_card.usb-SEEED_ReSpeaker",
        "k:bluez_card.7C_E9",
        "k:virtual",
    ]


def test_with_pins_known_a_stream_follows_the_default_or_shows_its_pin():
    following = replace(AUDIO.streams[1], pinned=False)
    pinned = replace(AUDIO.streams[1], index=10, pinned=True)
    unknown = replace(AUDIO.streams[1], index=11)
    filtered = replace(AUDIO.streams[0], pinned=True)
    shown = dict(mixer_strips(replace(AUDIO, streams=(filtered, following, pinned, unknown)), None))

    first = shown["s:8"]["routeItems"][0]
    assert first == {"value": FOLLOW_DEFAULT, "text": "Default · Phones"}
    assert (shown["s:8"]["routeIndex"], shown["s:8"]["routePinned"]) == (0, False)
    # pinned to Buds: the entry of Buds, with a pin, also if Buds were the default
    assert (shown["s:10"]["routeIndex"], shown["s:10"]["routePinned"]) == (2, True)
    # no PipeWire metadata: the outputs alone, as before
    assert [item["text"] for item in shown["s:11"]["routeItems"]] == ["Phones", "Buds"]
    # even loudness routes it: no list
    assert shown["s:7"]["routeItems"] == [{"value": "", "text": "Even loudness"}]


def test_a_bar_ends_at_150_or_100_percent_stretched_by_a_louder_volume_and_a_channel_at_its_own_end():
    assert [volume_maximum(v, 100) for v in (40, 100, 101, 130, 160)] == [100, 100, 125, 150, 175]
    loud = replace(AUDIO, streams=(replace(AUDIO.streams[1], volume=120),))
    music = ChannelView("music", kind="apps", volume=90, streams=(8,), max_volume=130, min_volume=20)
    daemon = DaemonView(channels=(music,), acts=True, mixes=True)

    on, off = dict(mixer_strips(loud, daemon)), dict(mixer_strips(loud, daemon, above=False))

    assert (on["s:8"]["maxVolume"], off["s:8"]["maxVolume"]) == (150, 125)
    assert (on[f"o:{PHONES}"]["maxVolume"], off[f"o:{PHONES}"]["maxVolume"]) == (150, 100)
    assert on["c:music"]["maxVolume"] == off["c:music"]["maxVolume"] == 130
    assert on["c:music"]["minVolume"] == 20
    # the bars of a group end together, at its furthest end, so their 100 % lines up: the channel with its rows
    assert (on["c:music"]["scaleEnd"], on["s:8"]["scaleEnd"]) == (150, 150)
    assert (off["c:music"]["scaleEnd"], off["s:8"]["scaleEnd"]) == (130, 130)
    # and the rows no channel holds, by section
    assert (on[f"o:{PHONES}"]["scaleEnd"], off[f"o:{PHONES}"]["scaleEnd"]) == (150, 100)


def test_unlocked_a_row_has_a_bar_per_channel_and_one_channel_moves_alone():
    stereo = replace(
        AUDIO.streams[1],
        channels=(0.9, 0.6),
        positions=("front-left", "front-right"),
        format=AudioFormat(2, 48000, "F32LE"),
    )
    audio = replace(AUDIO, streams=(stereo,))

    locked = dict(mixer_strips(audio, None))["s:8"]
    unlocked = dict(mixer_strips(audio, None, unlocked=frozenset({"app:Spotify"})))["s:8"]

    assert (locked["hasChannels"], locked["unlocked"], locked["lockKey"]) == (True, False, "app:Spotify")
    assert unlocked["channelBars"] == [{"name": "Front left", "volume": 90}, {"name": "Front right", "volume": 60}]
    assert (unlocked["formatText"], unlocked["formatTip"]) == ("Stereo · 48 kHz · 32-bit float", "2ch 48000Hz F32LE")
    assert channel_volumes((0.9, 0.6), 1, 80, 150) == (0.9, 0.8)
    assert channel_volumes((0.9, 0.6), 0, 400, 150) == (1.5, 0.6)
    assert channel_volumes((0.9, 0.6), 5, 80, 150) == (0.9, 0.6)


def test_a_format_and_a_channel_read_in_words():
    assert format_text(AudioFormat(6, 44100, "S16LE")) == (
        "5.1 surround · 44.1 kHz · 16-bit integer",
        "6ch 44100Hz S16LE",
    )
    assert format_text(AudioFormat(3, 16000, "S24_32LE"))[0] == "3 channels · 16 kHz · 24-bit integer"
    assert format_text(None) == ("", "")
    assert [position_name(p) for p in ("front-left", "mono", "aux0", "lfe")] == [
        "Front left",
        "Mono",
        "Aux 1",
        "Subwoofer",
    ]


def test_the_details_of_an_application_stay_open_across_a_pause_and_a_play() -> None:
    playing = {"s:7": "Brave", "s:9": "mpv"}
    # paused: the stream ended, the held row takes over; played again: a new stream
    held = {"a:Brave": "Brave", "s:9": "mpv"}
    again = {"s:12": "Brave", "s:9": "mpv"}

    after_pause = carry_expanded(frozenset({"s:7"}), playing, held)
    assert "a:Brave" in after_pause
    assert "s:12" in carry_expanded(after_pause, held, again)
    # a row of another application stays as it was
    assert "s:9" not in after_pause
