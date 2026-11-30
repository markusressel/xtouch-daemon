from xtouch_daemon.audio.model import AudioState, Capture, Device, Direction, Stream, gain_of


def output(name: str, description: str = "", running: bool = False) -> Device:
    return Device(name, description or name, Direction.OUTPUT, 50, False, running)


def stream(index: int, app: str, binary: str = "", corked: bool = False) -> Stream:
    return Stream(index, app, binary, 80, False, corked)


SPEAKER = output("alsa_output.analog", "Analog Stereo")
BUDS = output("bluez_output.buds", "Fairbuds 2", running=True)
MIC = Device("alsa_input.analog", "Analog Stereo", Direction.INPUT, 100, False, False)

STATE = AudioState(
    outputs=(SPEAKER, BUDS),
    inputs=(MIC,),
    streams=(stream(1, "Brave", "brave"), stream(2, "WEBRTC VoiceEngine", "Discord", corked=True), stream(3, "Brave")),
    default_output="bluez_output.buds",
    default_input="alsa_input.analog",
)


def capture(app: str, device: str | None, direction: Direction | None, corked: bool = False) -> Capture:
    return Capture(1, app, app.lower(), device, direction, corked)


def test_a_device_is_recorded_while_an_application_records_it() -> None:
    mic = Device("mic", "Mic", Direction.INPUT, 50, False, True)
    speaker = Device("speaker", "Speaker", Direction.OUTPUT, 50, False, True)
    # the monitor of the speaker is not the input of the same name
    mic_named_like_the_output = Device("speaker", "", Direction.INPUT, 50, False, True)
    state = AudioState(captures=(capture("OBS", "speaker", Direction.OUTPUT), capture("Discord", "mic", None)))

    assert state.is_recorded(speaker)
    assert not state.is_recorded(mic)
    assert not state.is_recorded(mic_named_like_the_output)
    assert not AudioState(captures=(capture("OBS", "speaker", Direction.OUTPUT, corked=True),)).is_recorded(speaker)


def test_applications_record_while_they_have_a_running_capture() -> None:
    state = AudioState(captures=(capture("Discord", "mic", Direction.INPUT), capture("OBS", None, None, corked=True)))

    assert state.records_matching(("disc",))
    assert not state.records_matching(("obs",))
    assert state.records_app("Discord")
    assert not state.records_app("OBS")
    assert not state.records_app("Disc")


def test_the_gain_is_the_cube_of_the_volume_as_pipewire_pulse_applies_it() -> None:
    # measured with PipeWire 1.6.10: pactl's 50 % is the channel volume 0.125
    assert gain_of(50, None, muted=False) == 0.125
    # the unrounded volume wins over the percent
    assert gain_of(1, 0.014, muted=False) == 0.014**3
    assert gain_of(100, 1.0, muted=True) == 0.0
    assert stream(1, "Brave").gain == 0.8**3
    assert Stream(1, "Brave", "", 80, True, False).gain == 0.0
    assert SPEAKER.gain == 0.125
    assert Device("x", "x", Direction.OUTPUT, 50, False, False, fraction=0.5).gain == 0.125
