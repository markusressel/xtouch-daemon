// A text that wraps and fades through when it changes (see `FadeText`); its height moves to the new one. `markup` is
// styled text (the few tags of `Text.StyledText`, which builds no document) that names theme colors as `@state` (see
// `slots_data.rich`); `text` is plain text, used while there is no `markup`.
import QtQuick
import XTouch

Item {
    id: richText
    property string markup
    property string text
    property color color: Theme.colors.text_muted
    property bool bold: false
    property int textFormat: markup !== "" ? Text.StyledText : Text.PlainText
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
