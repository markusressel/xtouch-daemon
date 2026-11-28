// The top of the inspector of a state: its title and id, where it is used, what the daemon says about it with its
// override, the last day, and the problems of the state as a whole.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import XTouch
import XTouch.Controls
import XTouch.Forms

Column {
    id: header
    required property QtObject backend
    readonly property var info: backend.inspector
    readonly property var live: backend.liveInfo
    signal slotPicked(int slot)

    function focusId() { title.focusId() }

    spacing: Theme.space.m

    EntryTitle {
        id: title
        width: parent.width
        prefix: "state"
        title: header.info.title
        idText: header.info.name
        reason: header.backend.idProblem
        tip: "The id: it names the state in conditions, Home Assistant and `xtouch-daemon mode`"
        onRenamed: name => header.backend.rename(name)
    }

    UsedBy {
        objectName: "state_used_by"
        backend: header.backend
        where: header.info.where
        none: header.info.none
        width: parent.width
        onSlotPicked: slot => header.slotPicked(slot)
    }

    RowLayout {
        width: parent.width
        spacing: Theme.space.s
        RichFadeText {
            objectName: "state_live"
            text: header.live.text
            pointSize: Theme.fontSize.body
            color: Theme.colors.text
            Layout.fillWidth: true
        }
        Segmented {
            objectName: "override"
            items: header.live.segments
            onPicked: value => header.backend.override(value)
        }
    }

    Reveal {
        width: parent.width
        shown: header.live.hasHistory
        HistoryBars {
            objectName: "state_history"
            backend: header.backend
            history: header.live.history
            width: parent.width
        }
    }

    ProblemText {
        objectName: "state_problem"
        width: parent.width
        text: header.info.problem
    }
}
