// The window of a panel that went out of the main window (View > Device at / Log at > In a window). `model` is the
// panel of `Panels` (window/panels.py): it shows here while it is shown and its place is `window`. The panel itself is
// a dock that `PanelArea` moves into the `contentItem` of this window.
import QtQuick
import QtQuick.Controls
import XTouch

ApplicationWindow {
    id: panelWindow
    required property var model
    required property Window main

    // the size it opens with; its height is the size the user kept for the panel, if that is more
    readonly property real preferredWidth: 720
    readonly property real leastHeight: 320

    title: model.title
    width: preferredWidth
    height: Math.max(leastHeight, model.size)
    visible: main.visible && model.shown && model.place === "window"
    transientParent: main

    // Closing the window hides the panel: `PanelArea` then moves the dock back to its parking item, which happens
    // while this window still exists. Without that the dock would be destroyed with the contentItem of this window.
    onClosing: model.setShown(false)
}
