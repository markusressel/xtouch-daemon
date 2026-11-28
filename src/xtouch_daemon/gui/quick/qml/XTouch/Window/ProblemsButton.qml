// The problems of the configuration in the footer: it shows while there are some, and a click lists them in a menu
// above the button; a click on a problem goes to its place.
import QtQuick
import QtQuick.Controls
import QtQml
import XTouch
import XTouch.Controls

ToolButton {
    id: button
    required property QtObject shell
    readonly property int count: shell.problems.length

    objectName: "problems_button"
    visible: opacity > 0
    opacity: count > 0 ? 1 : 0
    Behavior on opacity { NumberFade {} }
    text: shell.problemsText
    property string tip: "The problems of the configuration: a click lists them."
    onClicked: menu.visible ? menu.close() : menu.open()

    contentItem: Row {
        spacing: Theme.space.xs
        Icon {
            name: "alert-circle"
            size: Theme.iconSize.large
            color: Theme.colors.error
            anchors.verticalCenter: parent.verticalCenter
        }
        Label { text: button.text; color: Theme.colors.error; anchors.verticalCenter: parent.verticalCenter }
    }

    Menu {
        id: menu
        objectName: "problems_menu"
        // a press on the button leaves it to the button, which closes it (closed by the press, its click would
        // open it again)
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside | Popup.CloseOnPressOutsideParent
        y: -height
        Instantiator {
            model: button.shell.problems
            delegate: MenuItem {
                required property string modelData
                required property int index
                objectName: "problem_" + index
                text: modelData
                onTriggered: button.shell.pickProblem(index)
            }
            onObjectAdded: (index, object) => menu.insertItem(index, object)
            onObjectRemoved: (index, object) => menu.removeItem(object)
        }
    }
}
