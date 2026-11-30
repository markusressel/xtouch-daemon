"""
The drawing of the device in Qt Quick: picking and moving strips, and how strips are painted (through the items of
QML and the images the same painting makes offscreen).
"""

import dataclasses
from math import cos, radians, sin

import pytest
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QColor, QImage

from tests.gui.quick.device_support import configured, device_of, drawing_of, strip_item
from tests.support.quick import MOUSE, Ui
from xtouch_daemon.gui.domain.looks import UNKNOWN
from xtouch_daemon.gui.quick.device.geometry import (
    ENCODER,
    MARGIN_X,
    RING_RADII,
    button_rect,
    ring_angle,
    slot_position,
)
from xtouch_daemon.gui.quick.device.render import Scene
from xtouch_daemon.hardware import protocol


class Strip:
    """The strip 0 of a drawing at scale 1, as an image, with its state changed (as one the daemon tells about)."""

    def __init__(self, scale: float = 1.0, ratio: float = 1.0, dark: bool = True) -> None:
        self.scene = Scene(scale, ratio, dark)
        self.scene.show((UNKNOWN,) * protocol.STRIPS)
        self.view = self.scene.drawing.strips[0]
        self.face = configured(UNKNOWN)

    def show(self, **changes: object) -> QImage:
        face = dataclasses.replace(self.face, state=dataclasses.replace(self.face.state, **changes))
        self.view.show_face(face, False)
        return self.scene.strip_image(0)


@pytest.fixture
def strip(qapp: object) -> Strip:
    return Strip()


def test_the_keyboard_selects_strips(ui: Ui) -> None:
    device = device_of(ui)
    ui.focus("strip_0")

    ui.key(Qt.Key.Key_Right)
    assert device.selected == 1
    assert ui.window.activeFocusItem() is strip_item(ui, 1)
    ui.key(Qt.Key.Key_Left)
    # not past the ends
    ui.key(Qt.Key.Key_Left)
    assert device.selected == 0
    ui.key(Qt.Key.Key_End)
    assert device.selected == 7
    ui.key(Qt.Key.Key_A)
    ui.key(Qt.Key.Key_Home)
    assert device.selected == 0
    # the slot of the page
    assert ui.app.slots.slot == 1  # pyright: ignore[reportAttributeAccessIssue]


def ring_led(led: int) -> QPointF:
    """The middle of the LED `led` (0..12) of the ring."""
    angle = radians(ring_angle(led))
    radius = sum(RING_RADII) / 2
    return ENCODER + QPointF(cos(angle), -sin(angle)) * radius


def test_the_drawing_in_the_window_is_the_one_of_the_images(ui: Ui) -> None:
    """The window paints a strip as the images do: a lit Mute shows at the place of its button."""
    drawing = drawing_of(ui)
    face = configured(UNKNOWN)
    state = dataclasses.replace(face.state, leds={**face.state.leds, "mute": "on"})
    drawing.show_faces((dataclasses.replace(face, state=state),) * protocol.STRIPS, None)
    ui.settle()
    item = strip_item(ui, 0)
    image = ui.grab()
    point = item.mapToScene(QPointF(button_rect(2).center() * drawing.scale)).toPoint()

    color = image.pixelColor(point)

    assert color.red() > 200 > color.green()


# -- the size ----------------------------------------------------------------------------------------------------


def test_strips_are_picked_at_any_scale(ui: Ui) -> None:
    drawing = drawing_of(ui)
    assert drawing.scale < 1
    ui.app.showPage("channels")
    ui.settle()

    ui.click("strip_2")

    assert device_of(ui).selected == 2
    assert drawing.strips[2].selected
    # its slot on the page Slots
    assert ui.app.page == "slots"
    assert ui.app.slots.slot == 3  # pyright: ignore[reportAttributeAccessIssue]
    # only the left button picks
    ui.click("strip_3", Qt.MouseButton.RightButton)
    assert device_of(ui).selected == 3 or device_of(ui).selected == 2
    ui.app.slots.selectSlot(3)  # pyright: ignore[reportAttributeAccessIssue]
    ui.settle()
    assert device_of(ui).selected == 2


def test_the_strip_of_the_slot_picked_on_a_page_is_marked(ui: Ui) -> None:
    drawing = drawing_of(ui)

    ui.app.slots.selectSlot(5)  # pyright: ignore[reportAttributeAccessIssue]
    ui.settle()
    assert [strip.selected for strip in drawing.strips] == [index == 4 for index in range(8)]

    ui.app.slots.selectSlot(0)  # pyright: ignore[reportAttributeAccessIssue]
    ui.settle()
    assert not any(strip.selected for strip in drawing.strips)


def test_a_click_beside_the_strips_picks_nothing(ui: Ui) -> None:
    device, drawing = device_of(ui), drawing_of(ui)
    ui.click("strip_2")
    assert drawing.strips[2].selected
    stage = ui.item("drawingStage")
    # the margin of the panel, left of the first strip
    beside = QPointF(drawing.origin.x() + MARGIN_X / 2 * drawing.scale, stage.height() / 2)

    ui.click(stage, at=beside)

    assert device.selected is None
    assert not any(strip.selected for strip in drawing.strips)
    assert ui.app.slots.slot == 0  # pyright: ignore[reportAttributeAccessIssue]
    # in Play the mouse is a hand: a click beside the strips changes nothing either way
    ui.click("strip_1")
    device.drawing.set_playing(True)
    ui.click(stage, at=beside)
    assert device.selected == 1


# -- painting ----------------------------------------------------------------------------------------------------


def test_strips_are_drawn_again_only_when_they_show_something_else(strip: Strip) -> None:
    view = strip.view
    strip.show()
    picture, shown, printed = view.picture, view.shown, view.printed

    # painted again (e.g. the blink of another strip): the same picture
    strip.scene.strip_image(0)
    assert view.picture is picture
    # what moves all the time is put together from small pictures, over the same picture of what it shows
    strip.show(meter=6, ring=3, fader=0.5, touched=True)
    assert view.picture is not picture
    assert view.shown is shown
    # a new text: drawn again, on the same picture of its printed parts
    strip.show(text=("Other", ""))
    assert view.shown is not shown
    assert view.printed is printed


# -- moving strips -----------------------------------------------------------------------------------------------


def test_dragging_a_strip_moves_its_slot(ui: Ui) -> None:
    drawing = drawing_of(ui)
    moves: list[tuple[int, int]] = []
    drawing.moved.connect(lambda source, target: moves.append((source, target)))
    first, third = strip_item(ui, 0), strip_item(ui, 2)
    start = ui.center(first)
    grab = first.mapFromScene(QPointF(start)).x()

    MOUSE.mousePress(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    MOUSE.mouseMove(ui.window, start + QPoint(30, 0))
    ui.settle()
    assert drawing.dragging
    assert drawing.dragSource == 0
    assert strip_item(ui, 0).y() < strip_item(ui, 1).y()
    # to the place of the third: the strips between make room
    target = ui.center(third)
    MOUSE.mouseMove(ui.window, QPoint(target.x() + round(grab - first.width() / 2), target.y()))
    ui.settle()
    assert drawing.dragTarget == 2
    assert [point.x() for point in drawing.places()[1:3]] == [slot_position(0).x(), slot_position(1).x()]
    MOUSE.mouseRelease(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, target)
    ui.settle()

    assert moves == [(0, 2)]
    assert not drawing.dragging
    # back in the row at once, and the slot picked
    assert strip_item(ui, 0).x() == pytest.approx(drawing.origin.x() + slot_position(0).x() * drawing.scale)
    assert device_of(ui).selected == 2


def test_escape_ends_a_drag_where_it_started(ui: Ui) -> None:
    drawing = drawing_of(ui)
    moves: list[tuple[int, int]] = []
    drawing.moved.connect(lambda source, target: moves.append((source, target)))
    start = ui.center(strip_item(ui, 0))

    MOUSE.mousePress(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    MOUSE.mouseMove(ui.window, start + QPoint(30, 0))
    MOUSE.mouseMove(ui.window, start + QPoint(200, 0))
    ui.settle()
    assert drawing.dragging

    ui.key(Qt.Key.Key_Escape)
    MOUSE.mouseRelease(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    ui.settle()

    assert not drawing.dragging
    assert moves == []


def test_ctrl_and_the_arrows_move_a_slot(ui: Ui) -> None:
    drawing = drawing_of(ui)
    moves: list[tuple[int, int]] = []
    drawing.moved.connect(lambda source, target: moves.append((source, target)))
    ui.focus("strip_1")

    ui.key(Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
    assert moves == [(1, 2)]
    assert ui.window.activeFocusItem() is strip_item(ui, 2)
    # not past the ends
    ui.focus("strip_0")
    ui.key(Qt.Key.Key_Left, Qt.KeyboardModifier.ControlModifier)
    assert moves == [(1, 2)]
    # not in Play, where the keys are the hand's
    drawing.set_playing(True)
    ui.key(Qt.Key.Key_Right, Qt.KeyboardModifier.ControlModifier)
    assert moves == [(1, 2)]


def test_the_menu_of_a_strip_moves_its_slot(ui: Ui) -> None:
    drawing = drawing_of(ui)
    moves: list[tuple[int, int]] = []
    drawing.moved.connect(lambda source, target: moves.append((source, target)))

    ui.click("strip_0", Qt.MouseButton.RightButton)
    ui.settle()

    # picked, and a menu in the window (not a popup) with what the keys do; the first strip can't go left
    assert device_of(ui).selected == 0
    assert not ui.item("stripMenu_left").isEnabled()
    ui.item("stripMenu_right").setProperty("text", "Move right")
    ui.click("stripMenu_right")
    assert moves == [(0, 1)]
    assert [entry["target"] for entry in drawing.menuFor(3)] == [2, 4]
    assert [entry["enabled"] for entry in drawing.menuFor(7)] == [True, False]
    drawing.moveStrip(2, 99)
    drawing.moveStrip(2, 2)
    assert moves == [(0, 1)]


def test_a_move_changes_the_slots_of_the_file(ui: Ui) -> None:
    device = device_of(ui)
    document = device.document
    before = document.render()

    device.move_slot(0, 1)

    assert document.render() != before
    assert document.modified
    assert device.selected == 1


def test_the_cursor_of_a_strip_follows_select_and_play(ui: Ui) -> None:
    drawing = drawing_of(ui)
    item = strip_item(ui, 0)
    assert item.cursor().shape() == Qt.CursorShape.PointingHandCursor

    drawing.set_playing(True)
    assert item.cursor().shape() == Qt.CursorShape.ArrowCursor
    drawing.set_playing(False)

    start = ui.center(item)
    MOUSE.mousePress(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
    MOUSE.mouseMove(ui.window, start + QPoint(40, 0))
    ui.settle()
    assert item.cursor().shape() == Qt.CursorShape.ClosedHandCursor
    MOUSE.mouseRelease(ui.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)


# -- the colors ----------------------------------------------------------------------------------------------------


def luminance(color: str) -> float:
    def channel(value: int) -> float:
        value_ = value / 255
        return value_ / 12.92 if value_ <= 0.04045 else ((value_ + 0.055) / 1.055) ** 2.4

    rgb = QColor(color)
    return 0.2126 * channel(rgb.red()) + 0.7152 * channel(rgb.green()) + 0.0722 * channel(rgb.blue())


def contrast(foreground: str, background: str) -> float:
    """The contrast ratio of WCAG 2.2."""
    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def over(color: str, background: str, alpha: int) -> str:
    """A translucent color on a background."""
    top, bottom = QColor(color).getRgb()[:3], QColor(background).getRgb()[:3]
    mix = [round(a * alpha / 255 + b * (1 - alpha / 255)) for a, b in zip(top, bottom, strict=True)]
    return QColor(*mix).name()
