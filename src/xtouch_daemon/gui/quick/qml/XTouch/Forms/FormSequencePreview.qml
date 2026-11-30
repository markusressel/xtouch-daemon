// The preview of a startup or shutdown sequence (`SequencePreview` of `XTouch.Device`) above the options of its group
// in the form of `[device]`: it plays the sequence the values of the form make. `FormView` makes one per group about
// a sequence and gives it `part` (`startup` or `shutdown`).
import QtQuick
import XTouch
import XTouch.Device

SequencePreview {
    required property QtObject form
    // the sequence it plays
    property string part

    // `part` is set right after the item is made: until then it has no model
    model: part !== "" ? form.previewModel(part) : null
}
