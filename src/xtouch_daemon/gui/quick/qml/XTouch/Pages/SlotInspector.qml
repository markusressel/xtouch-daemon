// The inspector: the slot picked and its candidate picked, or the overview of all slots while nothing is picked. The
// two cross-fade, and so does what the inspector shows when another candidate is picked; parts that come and go grow
// in and out. The parts of the slot are `SlotCrumbs`, `SlotStatusBox`, the fields Shows and When, `SlotPlace` and
// `SlotControlsView`.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Forms

SmoothScroll {
    id: pane
    required property QtObject slots
    readonly property var info: slots.inspector
    readonly property bool inspecting: info.mode === "slot"
    readonly property real inset: Theme.space.l
    // the room of the labels Shows and When, so the fields start at the same x
    readonly property real labelWidth: 48
    objectName: "inspector"
    contentHeight: Math.max(height, content.y + content.height + endRoom)

    // both parts are there while they cross-fade
    Item {
        id: content
        x: Theme.space.s
        y: Theme.space.s
        width: pane.width - Theme.space.s - pane.inset
        height: pane.inspecting ? card.height : overview.height
        Behavior on height { ResizeAnimation {} }

        SlotOverview {
            id: overview
            slots: pane.slots
            width: parent.width
            opacity: pane.inspecting ? 0 : 1
            visible: opacity > 0
            Behavior on opacity { ResizeAnimation {} }
        }

        Card {
            id: card
            objectName: "inspector_card"
            width: parent.width
            opacity: pane.inspecting ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { ResizeAnimation {} }

            // another candidate (or slot): what the inspector shows dips and comes back with the new one
            Dip { item: column; key: pane.slots.slot + ":" + pane.slots.candidate }

            Column {
                id: column
                width: parent.width
                spacing: Theme.space.s

                SlotCrumbs {
                    width: parent.width
                    slots: pane.slots
                    title: pane.info.title
                }

                SlotStatusBox {
                    width: parent.width
                    slots: pane.slots
                    info: pane.info
                }

                // the candidate: its heading with Remove (the cards only add; the Delete key removes the one picked too),
                // what it shows, and when
                Reveal {
                    id: candidate
                    width: parent.width
                    shown: pane.info.hasCandidate
                    Column {
                        width: parent.width
                        spacing: Theme.space.xs
                        topPadding: Theme.space.s
                        readonly property Item showsField: shows
                        RowLayout {
                            width: parent.width
                            spacing: Theme.space.s
                            // its room above is the column's: the heading stays in line with the button
                            SectionHeader {
                                objectName: "candidate_title"
                                Layout.fillWidth: true
                                topPadding: 0
                                text: pane.info.candidateTitle
                            }
                            RemoveButton {
                                objectName: "remove_candidate"
                                tip: pane.info.removeTip
                                onClicked: pane.slots.remove(pane.slots.slot)
                            }
                        }
                        RowLayout {
                            width: parent.width
                            spacing: Theme.space.s
                            Label { text: "Shows"; Layout.preferredWidth: pane.labelWidth }
                            SlotShowsField {
                                id: shows
                                objectName: "shows_field"
                                Layout.fillWidth: true
                                info: pane.info
                                onCommitted: text => pane.slots.setShows(text)
                            }
                        }
                        RichFadeText {
                            width: parent.width
                            markup: pane.info.showHelp
                        }
                        RowLayout {
                            width: parent.width
                            spacing: Theme.space.s
                            Label { text: "When"; Layout.preferredWidth: pane.labelWidth }
                            ConditionField {
                                objectName: "when_field"
                                Layout.fillWidth: true
                                text: pane.info.when
                                stateNames: pane.info.conditionStates
                                targets: pane.info.conditionTargets
                                onCommitted: text => pane.slots.setWhen(text)
                            }
                        }
                        RichFadeText {
                            width: parent.width
                            markup: pane.info.whenHelp
                        }
                    }
                }

                // problems that belong to no row of the form below
                ProblemText {
                    objectName: "problem_text"
                    width: parent.width
                    text: pane.info.problem
                }

                SlotPlace {
                    width: parent.width
                    slots: pane.slots
                    info: pane.info
                }

                SlotControlsView {
                    width: parent.width
                    controls: pane.slots.controls
                }
            }
        }
    }

    Connections {
        target: pane.slots
        function onScrollRequested() { pane.scrollTo(0) }
        function onFocusShows() { if (candidate.contentItem) candidate.contentItem.showsField.focusAndSelect() }
    }
}
