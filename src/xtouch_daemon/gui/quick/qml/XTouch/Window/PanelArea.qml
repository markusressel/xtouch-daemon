// The panels Device and Log around the configuration: each is at a side of it (a split with handles), or in a window of
// its own. The configuration goes in as the content of this item and takes the room that is left.
//
// The panels are built once, in `Dock`s. Each side has a `Host` per panel: a split item that shows while its panel is
// shown at that side (a split ignores what is not visible). A dock goes into its host, into the window of its panel,
// or is parked: items that come and go would leave a split stale.
//
// A dock has a header (`PanelHeader`). While it is dragged, a picture of the panel follows the mouse (`ghost`) and the
// panels make room as they would after the drop: the panel leaves its side, and the host of the side the mouse is
// near (`Panels.dropPlace`) opens with a placeholder. Outside the window a note says that the panel opens in a
// window of its own; farther inside it stays. Hosts grow and shrink (`extent`), also when the View menu moves a panel.
// The dock stays in its host during the drag (its header holds the mouse); the drop moves it.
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

    // What the user dragged the handles to is kept when they let go. The panel is at that size already: its host
    // takes the kept size at once instead of growing to it from the size before the drag.
    function keepSizes() {
        for (const name of ["device", "log"]) {
            const model = panelModels[name], item = hosts[name + "_" + model.place]
            if (!model.shown || !item) continue
            item.keeping = true
            model.setSize(Math.round(item.vertical ? item.height : item.width))
            item.keeping = false
        }
    }

    // the header of a dock takes this much of the height of its panel
    readonly property real headerHeight: Theme.size.pillHeight + 2 * Theme.space.xxs

    // Where a panel goes that is dropped at `at` (a point of the window): `window` outside it, a side near one, ""
    // else.
    function dropPlace(at) {
        const content = main.contentItem
        if (at.x < 0 || at.y < 0 || at.x > content.width || at.y > content.height)
            return "window"
        const here = area.mapFromItem(null, at)
        return app.shell.panels.dropPlace(Math.max(0, Math.min(width, here.x)), Math.max(0, Math.min(height, here.y)),
                                          width, height)
    }

    function dragStarted(name, at) {
        const dock = panelItems[name]
        const grip = dock.mapFromItem(null, at)
        ghost.grip = Qt.point(grip.x / Math.max(1, dock.width), grip.y / Math.max(1, dock.height))
        ghost.at = area.mapFromItem(null, at)
        ghost.aspect = dock.height / Math.max(1, dock.width)
        ghost.source = ""
        dock.grabToImage(result => ghost.source = result.url)
        drop.name = name
        drop.place = ""
    }

    function dragMoved(name, at) {
        const place = dropPlace(at)
        ghost.at = area.mapFromItem(null, at)
        drop.name = name
        drop.place = place === panelModels[name].place ? "" : place
    }

    function dropped(name, at) {
        const place = dropPlace(at)
        const model = panelModels[name]
        if (place === "window" && model.place !== "window") {
            // the window opens where the header was let go
            const point = main.contentItem.mapToGlobal(at)
            panelWindows[name].x = point.x - ghost.grip.x * ghost.width
            panelWindows[name].y = point.y - ghost.grip.y * ghost.height
        }
        // first the place, then the end of the drag: the host the panel goes to has opened already
        if (place !== "" && place !== model.place) model.setPlace(place)
        drop.name = ""
        drop.place = ""
        ghost.source = ""
    }

    Item { id: parking; visible: false }

    component Host: Item {
        id: host
        required property string name
        required property string side
        readonly property var model: area.panelModels[name]
        readonly property bool vertical: side === "top" || side === "bottom"
        readonly property bool dragged: drop.name === name
        // the panel is at this side, or a drag would put it here
        readonly property bool open: dragged
            ? drop.place === side || (drop.place === "" && model.place === side)
            : model.shown && model.place === side
        readonly property bool placeholder: dragged && drop.place === side
        // how far it reaches into the split: it grows and shrinks while the panels make room
        property real extent: open ? model.size : 0
        // set while `keepSizes` keeps the size a handle was dragged to: the extent follows without moving
        property bool keeping: false
        Behavior on extent { enabled: !host.keeping; ResizeAnimation {} }
        // the split sets the preferred size itself when its handle is dragged: a binding wouldn't hold
        onExtentChanged: {
            SplitView.preferredHeight = extent
            SplitView.preferredWidth = extent
        }
        Component.onCompleted: extentChanged()
        visible: extent > 0
        clip: true
        readonly property bool whole: extent >= model.size
        SplitView.minimumHeight: vertical && whole ? model.minimumSize + area.headerHeight : 0
        SplitView.minimumWidth: !vertical && whole ? Theme.size.sidePanelMinimum : 0
        SplitView.fillWidth: false
        SplitView.fillHeight: false

        // where the dragged panel lands
        Rectangle {
            objectName: "panelPlaceholder_" + host.name + "_" + host.side
            anchors { fill: parent; margins: Theme.space.xs }
            visible: host.placeholder
            z: 1
            color: Theme.tint(Theme.colors.accent, Theme.wash.hover)
            border.width: 2
            border.color: Theme.colors.accent
            radius: Theme.radius.medium
            Label {
                anchors.centerIn: parent
                text: host.model.title
                font.bold: true
                color: Theme.colors.accent
            }
        }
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
            onDragStarted: at => area.dragStarted(dock.name, at)
            onDragMoved: at => area.dragMoved(dock.name, at)
            onDropped: at => area.dropped(dock.name, at)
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

    // what a drag of a header is about: the panel (`name`) and where it would go (`place`: a side, `window`, or "")
    QtObject {
        id: drop
        objectName: "panelDrop"
        property string name: ""
        property string place: ""
    }

    // a picture of the dragged panel under the mouse, held where the header was grabbed
    Image {
        id: ghost
        objectName: "panelGhost"
        property point at
        property point grip
        property real aspect: 0.5
        z: 2
        visible: drop.name !== "" && source != ""
        width: Theme.size.dragGhostWidth
        height: width * aspect
        x: at.x - grip.x * width
        y: at.y - grip.y * height
        opacity: 0.85
        fillMode: Image.Stretch
        smooth: true
        Rectangle {
            anchors.fill: parent
            color: "transparent"
            border.width: 2
            border.color: Theme.colors.accent
            radius: Theme.radius.small
        }
    }

    Pill {
        objectName: "panelDropNote"
        anchors.horizontalCenter: parent.horizontalCenter
        y: Theme.space.l
        z: 2
        visible: drop.place === "window"
        tone: "accent"
        text: "Let go to open " + (drop.name !== "" ? area.panelModels[drop.name].title : "") + " in a window of its own"
    }

    PanelWindow { id: deviceWindow; objectName: "deviceWindow"; model: area.panelModels.device; main: area.main }
    PanelWindow { id: logWindow; objectName: "logWindow"; model: area.panelModels.log; main: area.main }
}
