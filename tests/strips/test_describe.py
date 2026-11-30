"""
What the controls of a strip say they do (`StripController.describe()`): a line per control that does something, for
the tooltip of the virtual device.
"""

from tests.support.audio import output, stream
from tests.support.hardware import RecordingSurface
from tests.support.strips import ID, build, make, strips_of
from tests.support.tasks import settle
from xtouch_daemon.audio.model import AudioState
from xtouch_daemon.config.buttons import ButtonSetup
from xtouch_daemon.hardware.protocol import Button
from xtouch_daemon.strips.apps import AppGroupStrip
from xtouch_daemon.strips.base import Look, StripEnv
from xtouch_daemon.strips.describe import button_text, sentence

BROWSERS = ("brave", "firefox")
PLAYING = AudioState(streams=(stream(1, "Brave"),))


def test_a_button_says_what_a_press_and_a_hold_do() -> None:
    assert button_text(ButtonSetup()) is None
    assert button_text(ButtonSetup("talk")) == "Unmutes while held (push to talk)."
    assert button_text(ButtonSetup(hold="cycle_modes")) == "Hold: switches to the next mode."
    assert (
        button_text(ButtonSetup("toggle:night", hold="cycle_modes"))
        == "Press: toggles the state night. Hold: switches to the next mode."
    )
    assert sentence("done.") == "Done."


async def test_an_application_strip_says_what_its_controls_do(surface: RecordingSurface, env: StripEnv) -> None:
    look = Look("Browser", "yellow", buttons={Button.SELECT: ButtonSetup("launch"), Button.REC: ButtonSetup()})
    strip = AppGroupStrip(surface.strips[0], env, ID, BROWSERS, look, encoder="balance")
    strip.update(PLAYING)
    assert surface.strips[0].controls == {
        "fader": "The volume of Browser.",
        "encoder": "Turn: the balance of Browser. Push: centers it.",
        "mute": "Mutes Browser; again unmutes it.",
        "select": "Starts the application.",
    }


async def test_the_encoder_says_what_it_does_by_its_mode(surface: RecordingSurface, env: StripEnv) -> None:
    volume = AppGroupStrip(surface.strips[0], env, ID, BROWSERS, Look("Browser"))
    volume.update(PLAYING)
    assert surface.strips[0].controls["encoder"] == "Turn: the volume of Browser. Push: sets 100%."
    media = AppGroupStrip(surface.strips[1], env, ID, BROWSERS, Look("Browser"), encoder="media")
    media.update(PLAYING)
    assert surface.strips[1].controls["encoder"] == "Turn: seeks in the track of Browser. Push: plays or pauses."
    media.close()


async def test_a_device_strip_says_what_its_buttons_do(surface: RecordingSurface, env: StripEnv) -> None:
    strip = make(surface, env, label="Speakers")
    strip.update(AudioState(outputs=(output("speaker", 50),)))
    assert surface.strips[0].controls == {
        "fader": "The volume of Speakers.",
        "encoder": "Turn: the volume of Speakers. Push: sets 100%.",
        "mute": "Mutes Speakers; again unmutes it.",
        "select": "Makes the shown sound device the default.",
    }
    strip.close()


async def test_controls_a_slot_takes_are_left_to_its_claim(surface: RecordingSurface, env: StripEnv) -> None:
    strip = AppGroupStrip(
        surface.strips[0], env, ID, BROWSERS, Look("Browser", buttons={Button.REC: ButtonSetup("next")})
    )
    strip.update(PLAYING)
    assert {"fader", "encoder", "rec"} <= set(surface.strips[0].controls)
    # without the fader the encoder sets the volume; the taken controls are not described
    strip.set_taken(frozenset({"fader", "rec"}))
    assert set(surface.strips[0].controls) == {"encoder", "mute"}
    strip.set_taken(frozenset())
    assert {"fader", "encoder", "rec"} <= set(surface.strips[0].controls)


async def test_an_encoder_bound_to_a_program_says_so(surface: RecordingSurface, env: StripEnv) -> None:
    (config,) = strips_of(
        """
[channel.screen]
type = "output"
device = "speaker"
encoder = { set = ["volume", "{value}"], push = 50 }
"""
    )
    strip = build(config, surface.strips[0], env)
    strip.update(AudioState(outputs=(output("speaker", 50),)))
    controls = surface.strips[0].controls
    assert controls["fader"] == "The volume of speaker."
    assert controls["encoder"] == "Turn: a value, with a program of your own. Push: sets a value."
    strip.close()


async def test_a_custom_strip_says_what_its_parts_do(surface: RecordingSurface, env: StripEnv) -> None:
    (config,) = strips_of(
        """
[channel.screen]
type = "custom"
fader = { set = ["brightness", "{value}"] }
select = { press = { run = ["sysctrl", "reset"] } }
mute = "off"
"""
    )
    strip = build(config, surface.strips[0], env)
    strip.update(AudioState())
    await settle()
    assert surface.strips[0].controls == {
        "fader": "Sets a value with a program of your own.",
        "encoder": "Turn: a value, with a program of your own.",
        "select": "Runs a program of your own.",
    }
    strip.close()
