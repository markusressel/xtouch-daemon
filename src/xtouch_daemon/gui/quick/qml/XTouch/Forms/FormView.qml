// The form of a `Form` (see `forms/form.py`): a row per option under the headings of its groups, with a line between
// rows. A row that comes and goes (an option shown with another one) grows in and out; a new value changes the row in
// place. Beside the options of a group about a part of the strip goes a preview of what they do (`preview`, by default
// a `FormPartPreview`): left of the options while the form is wide, above them while it is narrow. Beside them, it
// stays in view while its group scrolls by, and shows what the option whose field has the focus does. A group about a
// startup or shutdown sequence has all strips playing it above its options (`sequencePreview`). Everything is given
// by the form; there is no code per option.
import QtQuick
import QtQuick.Controls
import XTouch
import XTouch.Controls

Column {
    id: view
    required property QtObject form
    // the column of names; pages that show several forms give the widest one so their fields line up
    property real titleWidth: form.titleWidth
    // what a group with a `preview` shows beside its options; it gets `part` (`encoder`, `display`, ...)
    property Component preview: FormPartPreview { form: view.form }
    // what a group about a sequence (`startup`, `shutdown`) shows above its options: all strips, playing it
    property Component sequencePreview: FormSequencePreview { form: view.form }
    // the width of a preview: the options of a group make room for it while the form is wide enough
    readonly property real previewWidth: form.previewWidth
    // the room a preview takes beside the options: the preview and the gap to them
    readonly property real previewSpace: previewWidth + Theme.space.l
    // the options need this much room (in heights of a control) before a preview takes some beside them
    readonly property real optionsRoom: 20 * Theme.controlHeight
    readonly property bool wide: width >= previewSpace + optionsRoom
    signal revealed(Item item)

    // what the form scrolls in (the nearest `Flickable` around it), null for none
    readonly property Item scroller: {
        for (let item = view.parent; item; item = item.parent) {
            if (item.contentY !== undefined && item.contentItem !== undefined) return item
        }
        return null
    }
    // the top of what shows of the form, in its own coordinates: a preview beside its options stays below it
    readonly property real viewTop: scroller
        ? (view.y, scroller.contentY, view.mapFromItem(scroller.contentItem, 0, scroller.contentY).y)
        : -Infinity

    // The field of an option took the focus: the preview of its group shows what that option does. The focus in a
    // preview itself (its ‹ and ›) changes nothing.
    readonly property Item focused: Window.activeFocusItem
    onFocusedChanged: {
        let item = focused
        while (item && item.parent !== view) {
            if (item.objectName === "groupPreview") return
            item = item.parent
        }
        if (item && item.spec && item.spec.preview !== "" && !item.spec.previewSequence)
            form.previewModel(item.spec.preview).focusOption(item.key)
    }

    spacing: 0

    // the form re-reads the document only while it is on screen
    Binding { target: view.form; property: "active"; value: view.visible }

    // the rows made so far by the name of their option (the `Repeater` lists a row only some time after it is complete)
    readonly property var made: ({})
    // The option that a request asked to show. The rows are made over several frames, and a field takes the focus only
    // once its row shows with the field made: the row says so (`tryReveal`) at each step on the way.
    property string wanted: ""

    // Shows the row of an option and gives its field the focus; at once if the row is ready, else when it is.
    function reveal(name) {
        const row = made[name]
        // an option that is not shown (it depends on another one) has nothing to wait for
        wanted = row && row.info.visible === false ? "" : name
        if (row) tryReveal(row)
    }

    function tryReveal(row) {
        if (row.key !== wanted || !row.visible || !row.fieldReady || !row.inWindow) return
        wanted = ""
        form.takeReveal()
        row.focusField()
        revealed(row)
    }

    Connections {
        target: view.form
        function onRevealRequested(name) { view.reveal(name) }
    }
    // a request that came before the view was made
    Component.onCompleted: {
        const name = form.takeReveal()
        if (name !== "") reveal(name)
    }

    // How much taller than its options the preview of the group of row `index` is: the last row of the group makes
    // room for the rest (the preview stands beside the options, it takes no room of its own).
    function lacking(index) {
        let content = 0
        for (let i = index; i >= 0; i--) {
            const found = rows.itemAt(i)
            if (!found) return 0
            content += found.bodyHeight
            if (found.spec.groupStart) {
                const preview = found.previewHeight
                return Math.max(0, found.headingHeight + preview - content)
            }
        }
        return 0
    }

    // How far the preview of the group of row `index` (its first row) moves down to stay in view: down to the top of
    // what shows, but not out of its group.
    function stick(index, line) {
        const top = line.y + line.headingHeight
        let bottom = top
        for (let i = index; i < rows.count; i++) {
            const found = rows.itemAt(i)
            if (!found) break
            bottom = found.y + found.height
            if (found.spec.groupEnd === true) break
        }
        const room = Math.max(0, bottom - top - line.previewHeight)
        return Math.min(room, Math.max(0, viewTop + Theme.space.m - top))
    }

    Repeater {
        id: rows
        model: view.form.rows
        onItemAdded: (index, item) => { if (item.key === view.wanted) view.reveal(view.wanted) }

        Item {
            id: line
            required property string key
            required property var spec
            required property var info
            required property int index
            // the preview stands beside the options (not above them) in this row
            readonly property bool beside: line.spec.preview !== "" && !line.spec.previewSequence && view.wide
            readonly property real bodyHeight: shownRow.contentItem ? shownRow.contentItem.height : 0
            readonly property real headingHeight: shownRow.contentItem ? shownRow.contentItem.headingHeight : 0
            property real previewHeight: 0
            // the preview of a group stands out of its first row: that row is over the ones below
            z: line.spec.groupStart && line.beside ? 1 : 0
            objectName: "row_" + key
            width: view.width
            height: stack.height

            // the field of the row is made (it is, after the row and its content)
            readonly property bool fieldReady: shownRow.contentItem !== null && shownRow.contentItem.fieldReady
            // a row built over several frames comes into the window only at the end: a focus given before is lost
            readonly property bool inWindow: Window.window !== null
            onInWindowChanged: view.tryReveal(line)
            Component.onCompleted: { view.made[key] = line; view.tryReveal(line) }
            Component.onDestruction: if (view.made[key] === line) delete view.made[key]
            // a request for the row waits for it to show with its field made
            onVisibleChanged: view.tryReveal(line)
            onFieldReadyChanged: view.tryReveal(line)

            function focusField() { if (shownRow.contentItem) shownRow.contentItem.focusField() }

            // the preview of the group beside its options, under the heading: it stands over the rows of the group
            // (they are indented, and the last one makes room for what it is taller by)
            Loader {
                objectName: "groupPreview"
                y: line.headingHeight + (active ? view.stick(line.index, line) : 0)
                active: line.spec.groupStart && line.beside
                sourceComponent: view.preview
                onLoaded: {
                    item.part = line.spec.preview
                    line.previewHeight = Qt.binding(() => item ? item.implicitHeight : 0)
                }
            }

            Column {
                id: stack
                width: parent.width
                spacing: 0

                Reveal {
                    id: shownRow
                    width: parent.width
                    shown: line.info.visible !== false
                    Column {
                        id: body
                        width: parent.width
                        readonly property real headingHeight: heading.height
                        readonly property bool fieldReady: option.fieldReady
                        function focusField() { option.focusField() }
                        Item {
                            id: heading
                            width: parent.width
                            height: line.spec.groupStart && line.spec.group !== "" ? headingText.height + Theme.space.s : 0
                            visible: height > 0
                            Label {
                                id: headingText
                                text: line.spec.group.toUpperCase()
                                font.pointSize: Theme.fontSize.caption
                                font.bold: true
                                font.letterSpacing: 1
                                color: Theme.colors.text_muted
                                topPadding: Theme.space.m
                                width: parent.width
                            }
                        }
                        // the preview of the group: above its options, or beside them (then it takes no room here)
                        Item {
                            width: parent.width
                            height: line.spec.groupStart && line.spec.preview !== "" && !line.beside ? above.height + Theme.space.s : 0
                            visible: height > 0
                            Loader {
                                id: above
                                active: line.spec.groupStart && line.spec.preview !== "" && !line.beside
                                sourceComponent: line.spec.previewSequence ? view.sequencePreview : view.preview
                                onLoaded: item.part = line.spec.preview
                            }
                        }
                        Divider {
                            x: line.beside ? view.previewSpace : 0
                            width: parent.width - x
                            visible: line.info.divided === true
                        }
                        OptionRow {
                            id: option
                            x: line.beside ? view.previewSpace : 0
                            width: parent.width - x
                            form: view.form
                            spec: line.spec
                            info: line.info
                            titleWidth: view.titleWidth
                            suggestKey: line.spec.suggestKey
                            onValueEdited: value => view.form.setValue(line.key, value)
                            onResetRequested: view.form.reset(line.key)
                        }
                    }
                }
                // the last row of a group with its preview beside it: room for what the preview is taller by
                Item {
                    width: parent.width
                    height: line.beside && line.spec.groupEnd === true ? view.lacking(line.index) : 0
                }
            }
        }
    }
}
