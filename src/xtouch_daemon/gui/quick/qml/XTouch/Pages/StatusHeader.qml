// The top line of a box about a connection: what it is about, a pill with how it is doing (`status`: `text`, `tone`,
// `tip`), and at the right the button it gets as its child (a test, an install).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls

RowLayout {
    id: header
    property string name
    // the object name of the pill
    property string pillName
    property var status: ({ text: "", tone: "neutral", tip: "" })

    spacing: Theme.space.s

    Label {
        text: header.name
        color: Theme.colors.text_muted
    }
    Pill {
        objectName: header.pillName
        text: header.status.text
        tone: header.status.tone
        ToolTip.visible: hovered && header.status.tip !== ""
        ToolTip.text: header.status.tip
    }
    Item { Layout.fillWidth: true }
}
