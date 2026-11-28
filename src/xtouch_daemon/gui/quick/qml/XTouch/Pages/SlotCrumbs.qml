// The path at the top of the inspector: `Slot 3: 1 games › 2 apps › dark`. The title is the slot, each crumb a
// candidate (a click picks it; the one picked, clicked again, picks the slot alone). Which is picked is the backend's
// to say (`row.picked`), the crumbs only show it.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Flow {
    id: crumbs
    required property QtObject slots
    required property string title
    spacing: Theme.space.xs

    Text {
        objectName: "inspector_title"
        height: Theme.controlHeight
        verticalAlignment: Text.AlignVCenter
        text: crumbs.title
        color: Theme.colors.slot
        font.bold: true
        font.pointSize: Theme.fontSize.section
    }
    Repeater {
        model: crumbs.slots.crumbs
        Row {
            id: crumbItem
            required property var row
            required property string key
            spacing: Theme.space.xs
            Item {
                visible: crumbItem.row.follows
                width: chevron.width
                height: Theme.controlHeight
                Icon {
                    id: chevron
                    anchors.verticalCenter: parent.verticalCenter
                    name: "chevron-right"
                    size: Theme.iconSize.small
                    color: Theme.colors.text_muted
                }
            }
            SlotCrumb {
                objectName: "crumb_" + crumbItem.key
                text: crumbItem.row.text
                mark: crumbItem.row.mark
                picked: crumbItem.row.picked
                tip: crumbItem.row.tip
                onClicked: crumbs.slots.pickCrumb(crumbItem.row.row)
            }
        }
    }
}
