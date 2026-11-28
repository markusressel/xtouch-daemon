// A text that wraps and fades through when it changes (see `FadeText`); its height moves to the new one. `markup` is
// rich text that names theme colors as `@state` (see `slots_data.rich`); `text` is plain text, used while there is no
// `markup`.
import QtQuick
import XTouch

Item {
    id: richText
    property string markup
    property string text
    property color color: Theme.colors.text_muted
    property bool bold: false
    property int textFormat: markup !== "" ? Text.RichText : Text.PlainText
    property int wrapMode: Text.Wrap
    property real pointSize: Theme.fontSize.caption
    readonly property string resolved: markup !== "" ? Theme.rich(markup) : text

    implicitHeight: fade.implicitHeight
    implicitWidth: fade.implicitWidth
    Behavior on implicitHeight { ResizeAnimation {} }

    FadeText {
        id: fade
        width: richText.width
        text: richText.resolved
        color: richText.color
        bold: richText.bold
        font.pointSize: richText.pointSize
        textFormat: richText.textFormat
        wrapMode: richText.wrapMode
        onLinkActivated: link => Qt.openUrlExternally(link)
    }
}
