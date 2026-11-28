// The ground of the bars around the pages (menu bar, footer, rail, log): the chrome color, and a hairline at the
// `edge` where it meets the page: `top`, `bottom`, `left`, `right`, or "" for none. `fill` is the color, for a panel
// that is not chrome (the log is sunken).
import QtQuick
import XTouch
import XTouch.Controls

Rectangle {
    id: chrome
    property string edge: ""
    property color fill: Theme.colors.chrome

    color: fill
    Behavior on color { ColorFade {} }

    Divider {
        visible: chrome.edge !== ""
        vertical: chrome.edge === "left" || chrome.edge === "right"
        anchors.top: chrome.edge === "top" ? chrome.top : undefined
        anchors.bottom: chrome.edge === "bottom" ? chrome.bottom : undefined
        anchors.left: chrome.edge === "left" ? chrome.left : undefined
        anchors.right: chrome.edge === "right" ? chrome.right : undefined
    }
}
