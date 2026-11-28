// The panels Device and Log around the configuration: each is at a side of it (a split with handles), or in a window of
// its own. The configuration goes in as the content of this item and takes the room that is left.
//
// The panels are built once, in `Dock`s. Each side has a `Host` per panel: a split item that shows while its panel is
// shown at that side (a split ignores what is not visible). A dock goes into its host, into the window of its panel,
// or is parked: items that come and go would leave a split stale.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Device

Item {
    id: area
    required property QtObject app
    required property Window main
    default property alias configuration: middleContent.data

    readonly property var panelModels: ({ device: app.shell.panels.device, log: app.shell.panels.log })
    readonly property var panelItems: ({ device: devicePanel, log: logPanel })
    readonly property var panelWindows: ({ device: deviceWindow, log: logWindow })
    // the least width of a panel at the left or right (its least height is `minimumSize` of its model)
    readonly property real sideMinimum: 240
    // the least height of the configuration between the panels above and under it
    readonly property real configurationMinimumHeight: 200
    // the least width of the configuration between the panels at its sides
    readonly property real configurationMinimumWidth: 400

    Component.onCompleted: arrange()
    Connections { target: area.panelModels.device; function onChanged() { area.arrange() } }
    Connections { target: area.panelModels.log; function onChanged() { area.arrange() } }

    // Puts each dock where its panel is now. A panel that closes its window is parked here first (see `PanelWindow`).
    function arrange() {
        for (const name of ["device", "log"]) {
            const model = panelModels[name]
            let target = parking
            if (model.shown)
                target = model.place === "window" ? panelWindows[name].contentItem : hosts[name + "_" + model.place]
            panelItems[name].parent = target
        }
    }

    // what the user dragged the handles to is kept when they let go
    function keepSizes() {
        for (const name of ["device", "log"]) {
            const model = panelModels[name], item = hosts[name + "_" + model.place]
            if (!model.shown || !item) continue
            model.setSize(Math.round(item.vertical ? item.height : item.width))
        }
    }

    Item { id: parking; visible: false }

    component Host: Item {
        required property string name
        required property string side
        readonly property var model: area.panelModels[name]
        readonly property bool vertical: side === "top" || side === "bottom"
        visible: model.shown && model.place === side
        SplitView.preferredHeight: model.size
        SplitView.preferredWidth: model.size
        SplitView.minimumHeight: vertical ? model.minimumSize : 0
        SplitView.minimumWidth: vertical ? 0 : area.sideMinimum
        SplitView.fillWidth: false
        SplitView.fillHeight: false
    }

    component Dock: Item {
        anchors.fill: parent
    }

    readonly property var hosts: ({
        device_top: deviceTop, device_bottom: deviceBottom, device_left: deviceLeft, device_right: deviceRight,
        log_top: logTop, log_bottom: logBottom, log_left: logLeft, log_right: logRight
    })

    SplitView {
        objectName: "panes"
        anchors.fill: parent
        orientation: Qt.Vertical
        onResizingChanged: if (!resizing) area.keepSizes()

        Host { id: deviceTop; name: "device"; side: "top" }
        Host { id: logTop; name: "log"; side: "top" }

        Item {
            objectName: "middle"
            SplitView.fillHeight: true
            SplitView.minimumHeight: area.configurationMinimumHeight

            SplitView {
                anchors.fill: parent
                orientation: Qt.Horizontal
                onResizingChanged: if (!resizing) area.keepSizes()

                Host { id: deviceLeft; name: "device"; side: "left" }
                Host { id: logLeft; name: "log"; side: "left" }

                Item {
                    id: middleContent
                    objectName: "configuration"
                    SplitView.fillWidth: true
                    SplitView.fillHeight: true
                    SplitView.minimumWidth: area.configurationMinimumWidth
                }

                Host { id: deviceRight; name: "device"; side: "right" }
                Host { id: logRight; name: "log"; side: "right" }
            }
        }

        Host { id: deviceBottom; name: "device"; side: "bottom" }
        Host { id: logBottom; name: "log"; side: "bottom" }
    }

    Dock {
        id: devicePanel
        parent: parking
        DevicePanel { objectName: "devicePanel"; anchors.fill: parent; app: area.app }
    }

    Dock {
        id: logPanel
        parent: parking
        LogPanel { anchors.fill: parent; app: area.app }
    }

    PanelWindow { id: deviceWindow; objectName: "deviceWindow"; model: area.panelModels.device; main: area.main }
    PanelWindow { id: logWindow; objectName: "logWindow"; model: area.panelModels.log; main: area.main }
}
