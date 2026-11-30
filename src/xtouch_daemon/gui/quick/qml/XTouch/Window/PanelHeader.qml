// The header of a panel (Device, Log): its title on a grip, a menu of the places it can be at, a button that moves it
// into a window of its own (or back from there), and one that hides it. `model` is the panel of `Panels`
// (window/panels.py). A drag of the grip moves the panel: `PanelArea` takes a picture of it (`dragStarted`), shows
// where it would go (`dragMoved`) and puts it there (`dropped`), with points of the window (scene): the header itself
// moves meanwhile, as the panel makes room.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

Rectangle {
    id: header
    required property var model
    // a drag moves the panel only inside the main window: a window of its own moves by its title bar
    readonly property bool inWindow: model.place === "window"
    readonly property bool dragging: drag.active
    signal dragStarted(point at)
    signal dragMoved(point at)
    signal dropped(point at)

    objectName: "panelHeader_" + model.name
    implicitHeight: Theme.size.pillHeight + 2 * Theme.space.xxs
    color: Theme.colors.chrome

    RowLayout {
        anchors { fill: parent; leftMargin: Theme.space.s; rightMargin: Theme.space.xxs }
        spacing: Theme.space.xxs

        Item {
            id: grip
            objectName: "panelGrip_" + header.model.name
            Layout.fillWidth: true
            Layout.fillHeight: true
            readonly property string tip: header.inWindow
                ? header.model.title
                : "Drag to another side of the window, or out of it into a window of its own"

            RowLayout {
                anchors.verticalCenter: parent.verticalCenter
                spacing: Theme.space.xs
                Icon {
                    visible: !header.inWindow
                    name: "drag"
                    size: Theme.iconSize.small
                    color: Theme.colors.text_muted
                }
                Label {
                    text: header.model.title
                    font.bold: true
                    font.pointSize: Theme.fontSize.caption
                    color: Theme.colors.text_muted
                }
            }
            HoverHandler {
                id: gripHover
                enabled: !header.inWindow
                cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            }
            ToolTip.visible: gripHover.hovered && !drag.active && !header.inWindow
            ToolTip.text: grip.tip
            DragHandler {
                id: drag
                enabled: !header.inWindow
                target: null
                onCentroidChanged: if (active) header.dragMoved(centroid.scenePosition)
                onActiveChanged: active ? header.dragStarted(centroid.scenePressPosition) : header.dropped(centroid.scenePosition)
            }
        }

        IconButton {
            id: placeButton
            objectName: "panelPlace_" + header.model.name
            implicitWidth: Theme.size.pillHeight
            implicitHeight: Theme.size.pillHeight
            iconName: "dock-" + (header.inWindow ? "window" : header.model.place)
            tip: "Move " + header.model.title + " to …"
            icon.width: Theme.iconSize.medium
            icon.height: Theme.iconSize.medium
            onClicked: places.popup(placeButton, 0, placeButton.height)
        }
        IconButton {
            objectName: "panelFloat_" + header.model.name
            implicitWidth: Theme.size.pillHeight
            implicitHeight: Theme.size.pillHeight
            iconName: header.inWindow ? "dock-" + header.model.side : "open-in-new"
            tip: header.inWindow ? "Back into the main window" : "Into a window of its own"
            icon.width: Theme.iconSize.medium
            icon.height: Theme.iconSize.medium
            onClicked: header.inWindow ? header.model.dock() : header.model.setPlace("window")
        }
        IconButton {
            objectName: "panelHide_" + header.model.name
            implicitWidth: Theme.size.pillHeight
            implicitHeight: Theme.size.pillHeight
            iconName: "close"
            tip: "Hide: View → " + header.model.title + " shows it again"
            icon.width: Theme.iconSize.medium
            icon.height: Theme.iconSize.medium
            onClicked: header.model.setShown(false)
        }
    }

    Menu {
        id: places
        objectName: "panelPlaces_" + header.model.name
        Instantiator {
            model: header.model.menu
            delegate: MenuItem {
                required property var modelData
                objectName: "panelPlaces_" + header.model.name + "_" + modelData.id
                text: modelData.text
                icon.source: "image://icon/" + modelData.icon
                checkable: true
                checked: modelData.checked
                onTriggered: header.model.setPlace(modelData.id)
            }
            onObjectAdded: (index, object) => places.insertItem(index, object)
            onObjectRemoved: (index, object) => places.removeItem(object)
        }
    }
}
