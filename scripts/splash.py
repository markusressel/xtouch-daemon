"""
The picture of the splash screen (`src/xtouch_daemon/gui/splash.png`): the name over the eight strips of the control
surface, in the look of the icon. The splash screen draws the version on it (`gui/splash.py`, `VERSION_AT`).

    uv run --extra gui python scripts/splash.py
"""

import math
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from xtouch_daemon.gui.splash import IMAGE, SIZE, VERSION_AT  # noqa: E402

LCDS = ("#3fe0e6", "#e64dff", "#ffd23f", "#3ee06a", "#ff9a2e", "#4d8bff", "#ff4d6d", "#3fe0e6")
"""The colors of the LCDs, as in the icon."""
FADERS = (0.55, 0.38, 0.72, 0.5, 0.62, 0.3, 0.45, 0.66)
"""Where the faders stand, from the bottom."""
RINGS = (0.35, 0.6, 0.85, 0.5, 0.7, 0.25, 0.55, 0.8)
"""How far the rings of the encoders are lit."""


def gradient(top: str, bottom: str, rect: QRectF) -> QBrush:
    fill = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    fill.setColorAt(0, QColor(top))
    fill.setColorAt(1, QColor(bottom))
    return QBrush(fill)


def strip(painter: QPainter, rect: QRectF, lcd: str, fader: float, ring: float) -> None:
    painter.setPen(QPen(QColor("#2f333b"), 1.5))
    painter.setBrush(gradient("#262a31", "#1a1d22", rect))
    painter.drawRoundedRect(rect, 7, 7)
    center = rect.center().x()
    # the encoder with its ring
    knob = QPointF(center, rect.top() + 26)
    painter.setPen(QPen(QColor("#3a3f47"), 3, cap=Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    arc = QRectF(knob.x() - 12, knob.y() - 12, 24, 24)
    painter.drawArc(arc, 225 * 16, -270 * 16)
    painter.setPen(QPen(QColor("#ff9a2e"), 3, cap=Qt.PenCapStyle.RoundCap))
    painter.drawArc(arc, 225 * 16, round(-270 * 16 * ring))
    shine = QRadialGradient(QPointF(knob.x() - 2, knob.y() - 3), 10)
    shine.setColorAt(0, QColor("#5a616c"))
    shine.setColorAt(1, QColor("#1d2025"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(shine))
    painter.drawEllipse(knob, 7.5, 7.5)
    # the LCD, glowing
    lcd_rect = QRectF(rect.left() + 5, rect.top() + 50, rect.width() - 10, 18)
    glow = QColor(lcd)
    for spread, alpha in ((7, 18), (4, 30), (2, 50)):
        glow.setAlpha(alpha)
        painter.setBrush(glow)
        painter.drawRoundedRect(lcd_rect.adjusted(-spread, -spread, spread, spread), 3 + spread, 3 + spread)
    painter.setBrush(QColor(lcd))
    painter.drawRoundedRect(lcd_rect, 3, 3)
    ink = QColor("#101215")
    ink.setAlpha(190)
    painter.setBrush(ink)
    painter.drawRoundedRect(QRectF(lcd_rect.left() + 4, lcd_rect.top() + 4, lcd_rect.width() - 8, 3), 1.5, 1.5)
    painter.drawRoundedRect(QRectF(lcd_rect.left() + 4, lcd_rect.top() + 10, lcd_rect.width() * 0.45, 3), 1.5, 1.5)
    # the buttons
    for row, lit in enumerate((False, fader > 0.6, False)):
        button = QRectF(rect.left() + 7, rect.top() + 80 + row * 13, rect.width() - 14, 8)
        painter.setBrush(QColor("#ff4d4d" if lit else "#353a42"))
        painter.drawRoundedRect(button, 2, 2)
    # the fader
    slot = QRectF(center - 2, rect.top() + 128, 4, rect.bottom() - rect.top() - 146)
    painter.setBrush(QColor("#050607"))
    painter.drawRoundedRect(slot, 2, 2)
    cap_y = slot.bottom() - fader * slot.height()
    cap = QRectF(center - 11, cap_y - 7, 22, 14)
    painter.setBrush(gradient("#e3e7ec", "#80868f", cap))
    painter.drawRoundedRect(cap, 3, 3)
    painter.setBrush(QColor("#1b1d21"))
    painter.drawRect(QRectF(cap.left(), cap.center().y() - 0.75, cap.width(), 1.5))


def render() -> QImage:
    width, height = SIZE
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    whole = QRectF(0, 0, width, height)
    painter.fillRect(whole, gradient("#1b1e23", "#0b0d10", whole))
    # a soft light behind the strips
    light = QRadialGradient(QPointF(width * 0.72, height * 0.45), width * 0.45)
    light.setColorAt(0, QColor(63, 224, 230, 34))
    light.setColorAt(1, QColor(63, 224, 230, 0))
    painter.fillRect(whole, QBrush(light))
    # the strips, each a bit lower than the one before: the surface seen from its left
    left, top, strip_width, gap = 318.0, 28.0, 30.0, 4.0
    for index in range(8):
        x = left + index * (strip_width + gap)
        drop = 3 * math.sin(index / 7 * math.pi)
        strip(painter, QRectF(x, top + drop, strip_width, height - 2 * top), LCDS[index], FADERS[index], RINGS[index])
    # the name
    painter.setPen(QColor("#f2f4f7"))
    title = QFont("Sans Serif", 24)
    title.setWeight(QFont.Weight.Bold)
    painter.setFont(title)
    painter.drawText(QPointF(34, 132), "xtouch-daemon")
    painter.setPen(QColor("#9aa3ae"))
    painter.setFont(QFont("Sans Serif", 11))
    painter.drawText(QPointF(36, 162), "The X-Touch Extender as a mixer")
    painter.drawText(QPointF(36, 182), "for PipeWire")
    # a line of the LCD colors under the name
    path = QPainterPath()
    path.addRoundedRect(QRectF(36, 196, 120, 3), 1.5, 1.5)
    accent = QLinearGradient(QPointF(36, 0), QPointF(156, 0))
    for at, color in enumerate(LCDS[:4]):
        accent.setColorAt(at / 3, QColor(color))
    painter.fillPath(path, QBrush(accent))
    painter.setPen(QPen(QColor("#30343c"), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(0.5, 0.5, width - 1, height - 1))
    painter.end()
    assert VERSION_AT[1] < height
    return image


def main() -> None:
    app = QGuiApplication(sys.argv[:1])
    assert render().save(str(IMAGE)), f"could not write {IMAGE}"
    print(IMAGE)
    del app


if __name__ == "__main__":
    main()
