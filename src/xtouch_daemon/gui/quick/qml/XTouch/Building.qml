// Whether the engine still builds something over several frames (see gui/quick/building.py): a `KeptLoader` shows its
// content only once nothing is built any more, so a page never shows half of itself.
pragma Singleton
import QtQuick

QtObject {
    readonly property bool busy: xtouchBuilding.busy
}
