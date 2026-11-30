// The form of a state in the order of the questions: a state or a mode, on while its sources are on or while a
// condition holds (never both: switching asks first, see `SwitchQuestion`), and the delays. What comes and goes grows in
// and out. The names of all rows stand in one column, `labelWidth` wide, also those of the rows that are no option.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls
import XTouch.Forms

Card {
    id: card
    required property QtObject backend
    readonly property var info: backend.inspector
    readonly property real labelWidth: Math.max(backend.modeForm.titleWidth, backend.sourcesForm.titleWidth,
                                                backend.delaysForm.titleWidth, measure.width)

    objectName: "state_form"
    spacing: Theme.space.xs

    TextMetrics { id: measure; text: "Condition  " }

    // State or mode
    LabeledRow {
        label: "Kind"
        width: parent.width
        labelWidth: card.labelWidth
        Segmented {
            objectName: "kind"
            items: card.info.kind
            onPicked: value => card.backend.setMode(value === "mode")
        }
    }
    LabeledRow {
        width: parent.width
        labelWidth: card.labelWidth
        RichFadeText { width: parent.width; text: card.info.kindHelp }
    }
    FormView {
        width: parent.width
        form: card.backend.modeForm
        titleWidth: card.labelWidth
    }
    Divider { width: parent.width }

    // sources or a condition
    LabeledRow {
        label: "On while"
        width: parent.width
        labelWidth: card.labelWidth
        Segmented {
            id: onWhile
            objectName: "on_while"
            items: card.info.onWhile
            onPicked: value => card.backend.setComposed(value === "condition")
        }
    }
    LabeledRow {
        width: parent.width
        labelWidth: card.labelWidth
        RichFadeText { width: parent.width; text: card.info.onWhileHelp }
    }
    Reveal {
        id: sources
        width: parent.width
        shown: !card.info.composed
        Column {
            width: parent.width
            spacing: Theme.space.xs
            // the menu of the sources opens at it
            readonly property Item addButton: add.contentItem
            RichFadeText {
                objectName: "sources_hint"
                width: parent.width
                text: card.info.sourcesHint
            }
            // the sources in a box of their own, with the button that adds one: where they start and end
            Rectangle {
                id: box
                objectName: "sources_box"
                readonly property real inset: Theme.space.s
                width: parent.width
                height: inside.height + 2 * inset
                radius: Theme.radius.medium
                // a step down from the card, a step up from the fields in it
                color: Theme.colors.surface
                border.width: 1
                border.color: Theme.colors.border
                Column {
                    id: inside
                    x: box.inset
                    y: box.inset
                    width: Math.floor(box.width - 2 * box.inset)
                    spacing: Theme.space.xs
                    FormView {
                        width: parent.width
                        form: card.backend.sourcesForm
                        // the fields line up with those above the box
                        titleWidth: card.labelWidth - box.inset
                    }
                    Reveal {
                        id: add
                        width: parent.width
                        shown: card.info.canAddSource
                        Button {
                            objectName: "add_source"
                            text: "Add source"
                            icon.source: "image://icon/plus"
                            onClicked: sourceMenu.toggle()
                        }
                    }
                }
            }
        }
    }
    Reveal {
        id: composed
        width: parent.width
        shown: card.info.composed
        onContentItemChanged: card.focusWhen()
        onVisibleChanged: card.focusWhen()
        Column {
            width: parent.width
            spacing: Theme.space.xs
            readonly property Item whenField: when
            LabeledRow {
                label: "Condition"
                width: parent.width
                labelWidth: card.labelWidth
                ConditionField {
                    id: when
                    objectName: "when_field"
                    width: parent.width
                    present: false
                    placeholder: "e.g. call and not gaming"
                    text: card.info.when
                    stateNames: card.info.whenStates
                    onCommitted: text => card.backend.setWhen(text)
                }
            }
            LabeledRow {
                width: parent.width
                labelWidth: card.labelWidth
                ProblemText {
                    objectName: "when_error"
                    width: parent.width
                    text: card.info.whenError
                }
            }
            LabeledRow {
                width: parent.width
                labelWidth: card.labelWidth
                HelpLabel {
                    width: parent.width
                    text: card.backend.tools.help(card.info.whenHelp, Theme.mode, card.backend.conditionLink)
                }
            }
        }
    }
    Divider { width: parent.width }

    // delays and the override
    ToolButton {
        objectName: "delays_toggle"
        text: "Delays and overrides"
        icon.source: "image://icon/" + (card.info.delaysOpen ? "chevron-down" : "chevron-right")
        display: AbstractButton.TextBesideIcon
        onClicked: card.backend.setDelaysOpen(!card.info.delaysOpen)
    }
    FormView {
        width: parent.width
        form: card.backend.delaysForm
        titleWidth: card.labelWidth
    }

    ActionMenu {
        id: sourceMenu
        objectName: "source_menu"
        anchor: sources.contentItem ? sources.contentItem.addButton : null
        onAboutToShow: sections = card.backend.sourceEntries()
        onTriggered: action => card.backend.addSource(action)
    }
    SwitchQuestion {
        backend: card.backend
        anchor: onWhile
    }

    // The field of the condition gets the focus when asked (`whenRequested`). The page is made over several frames: a
    // request that comes before the field is there or shows waits for it (`wantsWhen`).
    property bool wantsWhen: false
    // a part built over several frames comes into the window only at the end: a focus given before is lost
    readonly property bool inWindow: Window.window !== null
    onInWindowChanged: focusWhen()
    function focusWhen() {
        if (!wantsWhen || !composed.contentItem || !composed.visible || !inWindow) return
        wantsWhen = false
        card.backend.takeWhenRequest()
        composed.contentItem.whenField.editor.forceActiveFocus()
    }
    Connections {
        target: card.backend
        function onWhenRequested() { card.wantsWhen = true; card.focusWhen() }
    }
    Component.onCompleted: { wantsWhen = card.backend.takeWhenRequest(); focusWhen() }
}
