// The grip of a card of a list of tables (see `TableEntry`): dragging it up or down tells the list where the card would
// land (`dragged(y)`, `y` in the list: the middle of the grip) and when it was let go (`released()`).
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Label {
    id: grip
    // the card the grip belongs to: its place in the list is where the grip is
    required property Item entryCard
    signal dragged(real y)
    signal released()

    text: "⠿"
    color: Theme.colors.text_muted
    width: 16
    HoverHandler { id: hover; cursorShape: Qt.OpenHandCursor }
    ToolTip.visible: hover.hovered
    ToolTip.text: grip.tip
    required property string tip

    DragHandler {
        target: null
        yAxis.enabled: true
        xAxis.enabled: false
        onActiveChanged: if (!active) grip.released()
        onTranslationChanged: if (active) grip.dragged(grip.entryCard.y + grip.y + translation.y + grip.height / 2)
    }
}
