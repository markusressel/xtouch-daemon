// The rail at the left: a button per page, its icon (and its name, while `labels`); the page shown is marked, and the
// mark slides to the next one. The icon of a page has the color of what it edits (slots, channels, states).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Chrome {
    id: rail
    required property QtObject app
    property bool labels: app.shell.railLabels

    // the widest button as it is on its own: all buttons take it. Not the width of the column, which is that of its
    // widest button: the buttons would keep each other wide after the names are hidden.
    readonly property real widest: {
        let most = 0
        for (let at = 0; at < buttons.count; at++) {
            const button = buttons.itemAt(at)
            if (button)
                most = Math.max(most, button.implicitWidth)
        }
        return most
    }

    objectName: "rail"
    implicitWidth: widest + 2 * Theme.space.xs
    width: implicitWidth
    Behavior on width { ResizeAnimation {} }
    edge: "right"

    Rectangle {
        id: mark
        readonly property Item target: buttons.itemAt(rail.app.pages.findIndex(page => page.name === rail.app.page))
        x: Theme.space.xs
        y: column.y + (target ? target.y : 0)
        width: target ? target.width : 0
        height: target ? target.height : 0
        radius: Theme.radius.medium
        color: Theme.colors.accent_tint
        Behavior on y { ResizeAnimation {} }
    }

    Column {
        id: column
        x: Theme.space.xs
        y: Theme.space.s
        spacing: Theme.space.xs
        Repeater {
            id: buttons
            model: rail.app.pages
            ToolButton {
                required property var modelData
                required property int index
                objectName: "rail_" + modelData.name
                width: rail.widest
                icon.source: "image://icon/" + modelData.icon
                icon.width: Theme.iconSize.xlarge
                icon.height: Theme.iconSize.xlarge
                icon.color: modelData.hue !== "" ? Theme.colors[modelData.hue] : checked ? Theme.colors.accent : Theme.colors.text
                text: modelData.title
                display: rail.labels ? AbstractButton.TextUnderIcon : AbstractButton.IconOnly
                checked: rail.app.page === modelData.name
                background: Item {}
                ToolTip.visible: hovered
                ToolTip.text: modelData.title + " (Ctrl+" + (index + 1) + ")\n" + modelData.tip
                onClicked: rail.app.showPage(modelData.name)
            }
        }
    }

    // shows or hides the names of the pages under their icons
    ToolButton {
        id: toggle
        objectName: "rail_labels"
        anchors { bottom: parent.bottom; bottomMargin: Theme.space.s; horizontalCenter: parent.horizontalCenter }
        icon.source: "image://icon/" + (rail.labels ? "chevron-double-left" : "chevron-double-right")
        icon.width: Theme.iconSize.large
        icon.height: Theme.iconSize.large
        property string tip: rail.labels ? "Hide the names of the pages" : "Show the names of the pages"
        ToolTip.visible: hovered
        ToolTip.text: tip
        onClicked: rail.app.shell.setRailLabels(!rail.labels)
    }
}
