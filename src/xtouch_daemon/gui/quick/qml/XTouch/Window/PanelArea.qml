// The panels Device and Log around the configuration: each is at a side of it (a split with handles), or in a window of
// its own. The configuration goes in as the content of this item and takes the room that is left.
//
// The panels are built once, in `Dock`s. Each side has a `Host` per panel: a split item that shows while its panel is
// shown at that side (a split ignores what is not visible). A dock goes into its host, into the window of its panel,
// or is parked: items that come and go would leave a split stale.
//
// A dock has a header (`PanelHeader`): a drag of it shows where the panel would go (`drop`, a band at the side the
// pointer is near, or a note that it opens in a window of its own when the pointer is outside the window), and the
// panel goes there when it is let go. `Panels.dropPlace` decides the place.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
import XTouch.Device

Item {
    id: area
    required property QtObject app
    required property Window main
    default property alias configuration: middleContent.data

    readonly property var panelModels: ({ device: app.shell.panels.device, log: app.shell.panels.log })
    readonly property var panelItems: ({ device: devicePanel, log: logPanel })
    readonly property var panelWindows: ({ device: deviceWindow, log: logWindow })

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

    // the header of a dock takes this much of the height of its panel
    readonly property real headerHeight: Theme.size.pillHeight + 2 * Theme.space.xxs

    // Where a panel goes that is dropped at `at` (a point of its header): `window` outside the main window, a side
    // near one, "" else.
    function dropPlace(header, at) {
        const inWindow = header.mapToItem(main.contentItem, at)
        const content = main.contentItem
        if (inWindow.x < 0 || inWindow.y < 0 || inWindow.x > content.width || inWindow.y > content.height)
            return "window"
        const here = header.mapToItem(area, at)
        return app.shell.panels.dropPlace(Math.max(0, Math.min(width, here.x)), Math.max(0, Math.min(height, here.y)),
                                          width, height)
    }

    function dragMoved(name, header, at) {
        const place = dropPlace(header, at)
        drop.name = name
        drop.place = place === panelModels[name].place ? "" : place
    }

    function dropped(name, header, at) {
        const place = dropPlace(header, at)
        drop.name = ""
        drop.place = ""
        const model = panelModels[name]
        if (place === "" || place === model.place) return
        if (place === "window") {
            // the window opens where the header was let go
            const point = header.mapToGlobal(at)
            panelWindows[name].x = point.x - at.x
            panelWindows[name].y = point.y - at.y
        }
        model.setPlace(place)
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
        SplitView.minimumHeight: vertical ? model.minimumSize + area.headerHeight : 0
        SplitView.minimumWidth: vertical ? 0 : Theme.size.sidePanelMinimum
        SplitView.fillWidth: false
        SplitView.fillHeight: false
    }

    component Dock: Item {
        id: dock
        required property string name
        default property alias content: body.data
        anchors.fill: parent

        PanelHeader {
            id: header
            model: area.panelModels[dock.name]
            width: parent.width
            height: area.headerHeight
            onDragMoved: at => area.dragMoved(dock.name, header, at)
            onDropped: at => area.dropped(dock.name, header, at)
        }
        Item {
            id: body
            anchors { top: header.bottom; left: parent.left; right: parent.right; bottom: parent.bottom }
        }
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
            SplitView.minimumHeight: Theme.size.configurationMinimumHeight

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
                    SplitView.minimumWidth: Theme.size.configurationMinimumWidth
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
        name: "device"
        parent: parking
        DevicePanel { objectName: "devicePanel"; anchors.fill: parent; app: area.app }
    }

    Dock {
        id: logPanel
        name: "log"
        parent: parking
        LogPanel { anchors.fill: parent; app: area.app }
    }

    // where a dragged panel would go: a band at that side, or a note that it opens in a window of its own
    Item {
        id: drop
        objectName: "panelDrop"
        property string name: ""
        property string place: ""
        readonly property var model: name !== "" ? area.panelModels[name] : null
        readonly property bool side: place !== "" && place !== "window"
        anchors.fill: parent
        visible: name !== ""
        z: 1

        Rectangle {
            objectName: "panelDropBand"
            visible: drop.side
            readonly property real across: drop.model
                ? Math.min(drop.model.size + area.headerHeight, (drop.place === "top" || drop.place === "bottom" ? area.height : area.width) / 2)
                : 0
            x: drop.place === "right" ? area.width - across : 0
            y: drop.place === "bottom" ? area.height - across : 0
            width: drop.place === "left" || drop.place === "right" ? across : area.width
            height: drop.place === "top" || drop.place === "bottom" ? across : area.height
            color: Theme.tint(Theme.colors.accent, Theme.wash.hover)
            border.width: 2
            border.color: Theme.colors.accent
            radius: Theme.radius.medium
        }
        Pill {
            objectName: "panelDropNote"
            anchors.centerIn: parent
            visible: drop.place === "window"
            tone: "accent"
            text: "Let go to open " + (drop.model ? drop.model.title : "") + " in a window of its own"
        }
    }

    PanelWindow { id: deviceWindow; objectName: "deviceWindow"; model: area.panelModels.device; main: area.main }
    PanelWindow { id: logWindow; objectName: "logWindow"; model: area.panelModels.log; main: area.main }
}
