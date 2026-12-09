// The `watch` or the `poll` of a binding, one or the other, as one field (`ProgramChoice`): the kind at the start, the
// command line after it. Another kind keeps the line; an empty line is neither. The value is `{ kind, line }`; the
// binding makes its table of it (`tools.withFeed`).
import QtQuick
import XTouch

FieldBase {
    id: field
    focusTarget: choice.editor
    readonly property var feed: shown ?? ({ kind: "watch", line: "" })
    // the kind picked while there is no line yet
    property string picked: ""
    readonly property string kind: feed.line !== "" ? feed.kind : (picked || feed.kind)

    implicitHeight: choice.implicitHeight

    ProgramChoice {
        id: choice
        width: parent.width
        tools: field.form.tools
        kindName: "feed_" + field.spec.name + "_kind"
        lineName: "command_" + field.spec.name
        kind: field.kind
        line: field.feed.line
        placeholders: field.spec.placeholders ?? []
        items: field.spec.items ?? []
        problem: field.problem
        onPicked: text => {
            const kind = field.spec.items.find(item => item.text === text)?.program ?? ""
            if (kind === "") return
            field.picked = kind
            if (field.feed.line !== "") field.commit({ kind: kind, line: field.feed.line })
        }
        onCommitted: line => field.commit({ kind: field.kind, line: line })
    }
}
