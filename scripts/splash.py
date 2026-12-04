"""
The pictures of the splash screen (`src/xtouch_daemon/gui/splash/`): `base.png`, the name over the eight strips of the
control surface while they are dark, and `sprites.png`, the parts that light up and move. The geometry and the layout
of the sprites are those of `gui/splash/screen.py`; the colors those of the virtual device (`gui/domain/tokens.py`).

    uv run --extra gui python scripts/splash.py
"""

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QRadialGradient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from xtouch_daemon.gui.domain.tokens import LCD_COLORS, LCD_TEXT, Hardware  # noqa: E402
from xtouch_daemon.gui.splash import screen  # noqa: E402

HARDWARE = Hardware()


def gradient(top: str, bottom: str, rect: QRectF) -> QBrush:
    fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    fill.setColorAt(0, QColor(top))
    fill.setColorAt(1, QColor(bottom))
    return QBrush(fill)


def painter_on(image: QImage) -> QPainter:
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    return painter


def ring_leds(center: QPointF) -> list[QPointF]:
    """The 11 LEDs of a ring from the bottom left over the top to the bottom right, and the one under the knob."""
    leds = []
    for number in range(screen.RING_LEDS):
        angle = math.radians(225 - number * 270 / (screen.RING_LEDS - 1))
        leds.append(
            QPointF(
                center.x() + screen.RING_RADIUS * math.cos(angle), center.y() - screen.RING_RADIUS * math.sin(angle)
            )
        )
    leds.append(QPointF(center.x(), center.y() + screen.RING_RADIUS))
    return leds


def led(painter: QPainter, at: QPointF, color: str, lit: bool) -> None:
    if lit:
        glow = QColor(color)
        glow.setAlpha(70)
        painter.setBrush(glow)
        painter.drawEllipse(at, 2.6, 2.6)
    painter.setBrush(QColor(color))
    painter.drawEllipse(at, 1.5, 1.5)


def lcd(painter: QPainter, rect: QRectF, color: str, text: bool) -> None:
    """A lit LCD with its glow around it, and two lines of text."""
    glow = QColor(color)
    for spread, alpha in ((7, 16), (4, 28), (2, 48)):
        glow.setAlpha(alpha)
        painter.setBrush(glow)
        painter.drawRoundedRect(rect.adjusted(-spread, -spread, spread, spread), 3 + spread, 3 + spread)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(rect, 3, 3)
    if text:
        ink = QColor(LCD_TEXT)
        ink.setAlpha(190)
        painter.setBrush(ink)
        painter.drawRoundedRect(QRectF(rect.left() + 4, rect.top() + 4, rect.width() - 8, 3), 1.5, 1.5)
        painter.drawRoundedRect(QRectF(rect.left() + 4, rect.top() + 10, rect.width() * 0.45, 3), 1.5, 1.5)


def button(painter: QPainter, rect: QRectF, color: str) -> None:
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(rect, 2, 2)


def cap(painter: QPainter, rect: QRectF) -> None:
    painter.setBrush(gradient(HARDWARE.cap_top, HARDWARE.cap_bottom, rect))
    painter.drawRoundedRect(rect, 3, 3)
    painter.setBrush(QColor(HARDWARE.cap_line))
    painter.drawRect(QRectF(rect.left(), rect.center().y() - 0.75, rect.width(), 1.5))


def strip(painter: QPainter, index: int) -> None:
    """A dark strip: no light, no fader cap."""
    left, top = screen.strip_left(index), screen.STRIP_TOP
    rect = QRectF(left, top, screen.STRIP_WIDTH, screen.STRIP_HEIGHT)
    painter.setPen(QPen(QColor(HARDWARE.strip_edge), 1.5))
    painter.setBrush(gradient(HARDWARE.strip_top, HARDWARE.strip_bottom, rect))
    painter.drawRoundedRect(rect, 7, 7)
    painter.setPen(Qt.PenStyle.NoPen)
    knob = QPointF(left + screen.KNOB[0], top + screen.KNOB[1])
    for at in ring_leds(knob):
        led(painter, at, HARDWARE.led_off, lit=False)
    shine = QRadialGradient(QPointF(knob.x() - 2, knob.y() - 3), 10)
    shine.setColorAt(0, QColor(HARDWARE.knob_top))
    shine.setColorAt(1, QColor(HARDWARE.knob_bottom))
    painter.setBrush(QBrush(shine))
    painter.drawEllipse(knob, 8, 8)
    x, y, width, height = screen.LCD
    painter.setBrush(QColor(HARDWARE.lcd_bezel))
    painter.drawRoundedRect(QRectF(left + x - 1, top + y - 1, width + 2, height + 2), 4, 4)
    painter.setBrush(QColor(LCD_COLORS["off"]))
    painter.drawRoundedRect(QRectF(left + x, top + y, width, height), 3, 3)
    for number in range(len(screen.BUTTONS)):
        button(painter, button_rect(left, number), HARDWARE.key)
    center = left + screen.STRIP_WIDTH / 2
    painter.setBrush(QColor(HARDWARE.slot))
    painter.drawRoundedRect(QRectF(center - 2, top + screen.SLOT_TOP, 4, screen.SLOT_BOTTOM - screen.SLOT_TOP), 2, 2)


def button_rect(left: float, number: int) -> QRectF:
    return QRectF(
        left + screen.BUTTON_INSET,
        screen.STRIP_TOP + screen.BUTTON_TOP + number * screen.BUTTON_PITCH,
        screen.STRIP_WIDTH - 2 * screen.BUTTON_INSET,
        screen.BUTTON_HEIGHT,
    )


def base() -> QImage:
    width, height = screen.SIZE
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = painter_on(image)
    whole = QRectF(0, 0, width, height)
    painter.fillRect(whole, gradient(HARDWARE.panel_top, "#0b0d10", whole))
    # a soft light behind the strips
    light = QRadialGradient(QPointF(width * 0.72, height * 0.45), width * 0.45)
    light.setColorAt(0, QColor(63, 224, 230, 34))
    light.setColorAt(1, QColor(63, 224, 230, 0))
    painter.fillRect(whole, QBrush(light))
    for index in range(screen.STRIPS):
        strip(painter, index)
    painter.setPen(QColor("#f2f4f7"))
    title = QFont("Sans Serif", 24)
    title.setWeight(QFont.Weight.Bold)
    painter.setFont(title)
    painter.drawText(QPointF(34, 128), "xtouch-daemon")
    painter.setPen(QColor("#9aa3ae"))
    painter.setFont(QFont("Sans Serif", 11))
    painter.drawText(QPointF(36, 156), "The X-Touch Extender as a mixer")
    painter.drawText(QPointF(36, 176), "for PipeWire")
    painter.setPen(QPen(QColor(HARDWARE.panel_edge), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(0.5, 0.5, width - 1, height - 1))
    painter.end()
    return image


def ends(base: QImage, width: int, height: int) -> QImage:
    """The picture around the line of colors, see-through where the line is: a pill, round at both ends."""
    x, y = screen.RAINBOW[0], screen.RAINBOW[1]
    pill = QImage(width, height, QImage.Format.Format_ARGB32)
    pill.fill(Qt.GlobalColor.transparent)
    painter = painter_on(pill)
    painter.setBrush(QColor("white"))
    painter.drawRoundedRect(QRectF(0, 0, width, height), height / 2, height / 2)
    painter.end()
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    for row in range(height):
        for column in range(width):
            color = base.pixelColor(x + column, y + row)
            color.setAlpha(255 - pill.pixelColor(column, row).alpha())
            image.setPixelColor(column, row, color)
    return image


def sheet(base: QImage) -> QImage:
    layout = screen.sprites()
    width = max(x + w for x, _, w, _ in layout.values())
    height = max(y + h for _, y, _, h in layout.values())
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = painter_on(image)
    for color in screen.LCD_SPRITES:
        x, y, _, _ = layout[f"lcd-{color}"]
        rect = QRectF(x + screen.GLOW, y + screen.GLOW, screen.LCD[2], screen.LCD[3])
        lcd(painter, rect, LCD_COLORS[color], text=color != "white")
    for level in range(1, screen.RING_LEDS + 2):
        x, y, side, _ = layout[f"ring-{level}"]
        leds = ring_leds(QPointF(x + side / 2, y + side / 2))
        lit = leds if level > screen.RING_LEDS else leds[:level]
        for at in lit:
            led(painter, at, HARDWARE.ring, lit=True)
    for name in screen.BUTTONS:
        x, y, w, h = layout[f"button-{name}"]
        button(painter, QRectF(x, y, w, h), getattr(HARDWARE, name))
    x, y, w, h = layout["cap"]
    cap(painter, QRectF(x, y, w, h))
    # the line of colors: two turns side by side, each from the first color back to it
    x, y, w, h = layout["rainbow"]
    turn = w / 2
    line = QLinearGradient(QPointF(x, 0), QPointF(x + turn, 0))
    colors = screen.RAINBOW_COLORS
    for number, color in enumerate((*colors, colors[0])):
        line.setColorAt(number / len(colors), QColor(LCD_COLORS[color]))
    line.setSpread(QLinearGradient.Spread.RepeatSpread)
    painter.fillRect(QRectF(x, y, w, h), QBrush(line))
    # the gleam: white, brightest in its middle, nothing at its ends
    x, y, w, h = layout["gleam"]
    gleam = QLinearGradient(QPointF(x, 0), QPointF(x + w, 0))
    for at, alpha in ((0, 0), (0.5, 200), (1, 0)):
        gleam.setColorAt(at, QColor(255, 255, 255, alpha))
    painter.fillRect(QRectF(x, y, w, h), QBrush(gleam))
    x, y, w, h = layout["ends"]
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    painter.drawImage(QPointF(x, y), ends(base, w, h))
    painter.end()
    return image


def main() -> None:
    app = QGuiApplication(sys.argv[:1])
    picture = base()
    for image, path in ((picture, screen.BASE), (sheet(picture), screen.SPRITES)):
        assert image.save(str(path)), f"could not write {path}"
        print(path)
    del app


if __name__ == "__main__":
    main()
