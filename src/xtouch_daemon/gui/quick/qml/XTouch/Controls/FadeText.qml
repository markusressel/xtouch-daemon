// A text that fades through when it changes: the old one fades out, then the new one in, so the two never show on top
// of each other. Its width moves to the new one. A text that wraps (`wrapMode`) is as high as its lines; the links of
// rich text (`textFormat`) are `linkColor` and say `linkActivated`.
import QtQuick
import XTouch

Item {
    id: fadeText
    property string text
    property color color: Theme.colors.text
    property bool bold: false
    property alias font: shown.font
    property int elide: Text.ElideNone
    property int textFormat: Text.PlainText
    property int wrapMode: Text.NoWrap
    property color linkColor: Theme.colors.accent
    signal linkActivated(string link)

    implicitWidth: shown.implicitWidth
    implicitHeight: shown.implicitHeight
    Behavior on implicitWidth { ResizeAnimation {} }

    Text {
        id: old
        width: fadeText.width
        font: shown.font
        color: fadeText.color
        opacity: 0
        elide: fadeText.elide
        wrapMode: fadeText.wrapMode
        textFormat: fadeText.textFormat
    }
    Text {
        id: shown
        width: fadeText.width
        text: fadeText.text
        color: fadeText.color
        font.bold: fadeText.bold
        elide: fadeText.elide
        wrapMode: fadeText.wrapMode
        textFormat: fadeText.textFormat
        linkColor: fadeText.linkColor
        onLinkActivated: link => fadeText.linkActivated(link)
        HoverHandler { cursorShape: shown.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor }
    }
    property string previous: text
    onTextChanged: {
        if (Theme.fade > 0 && previous !== "" && previous !== text) {
            old.text = previous
            through.restart()
        }
        previous = text
    }
    SequentialAnimation {
        id: through
        ParallelAnimation {
            NumberAnimation { target: old; property: "opacity"; from: 1; to: 0; duration: Theme.fade * 0.5 }
            NumberAnimation { target: shown; property: "opacity"; from: 0; to: 0; duration: Theme.fade * 0.5 }
        }
        NumberAnimation { target: shown; property: "opacity"; from: 0; to: 1; duration: Theme.fade }
    }
}
