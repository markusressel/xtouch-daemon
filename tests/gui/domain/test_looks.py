import dataclasses

from tests.support.gui import strip_state
from xtouch_daemon.gui.domain.looks import device_faces, meter_leds
from xtouch_daemon.live.messages import SlotsState, SlotView, Snapshot


def test_the_device_shows_what_each_slot_shows():
    strips = (strip_state(("Speaker", "100%"), color="cyan"), *(strip_state() for _ in range(7)))
    views = (
        SlotView(1, 0, "out", None, None, ()),
        SlotView(2, 1, None, "auto", "app:Brave", ()),
    )
    slots = SlotsState("default", None, views, (), {})
    snapshot = Snapshot("x", True, sound_server=True, mqtt=None, strips=strips, slots=slots)

    first, second, third, *_ = device_faces(snapshot)

    assert (first.look.label, first.look.printed, first.look.detail) == ("Speaker", "out", "Shows out")
    assert first.live
    assert not first.dimmed
    assert (second.look.printed, second.look.detail, second.dimmed) == ("auto", "Shows app:Brave via auto", True)
    assert (third.look.printed, third.look.detail) == ("", "")
    # a daemon without slots: what the strips show, nothing printed
    plain = device_faces(dataclasses.replace(snapshot, slots=None))
    assert plain[0].look.printed == ""


def test_a_meter_lights_its_segments():
    assert [meter_leds(level) for level in range(15)] == [0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 7, 7, 8]
    assert (meter_leds(-1), meter_leds(15)) == (0, 8)
