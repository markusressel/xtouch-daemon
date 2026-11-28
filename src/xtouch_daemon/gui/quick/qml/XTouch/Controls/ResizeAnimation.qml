// The animation of something that grows, shrinks or moves (`Theme.resize`, easing out): `Behavior on height {
// ResizeAnimation {} }`.
import QtQuick
import XTouch

NumberAnimation {
    duration: Theme.resize
    easing.type: Easing.OutCubic
}
