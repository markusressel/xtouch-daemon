// A small square of a color, e.g. the backlight of an LCD.
import QtQuick
import XTouch

Rectangle {
    implicitWidth: Theme.dot.medium
    implicitHeight: Theme.dot.medium
    radius: Theme.radius.small / 2
    border.color: Theme.colors.control_border
    Behavior on color { ColorFade {} }
}
