// The Material 3 state layer: a wash of `colour` over its parent that deepens
// on hover and again on press, and the pointer handling that drives it.
// Declared last inside a control, so it draws over the content it tints.

import QtQuick
import qs.lib.services

MouseArea {
    id: root

    property color colour: Theme.c.on_surface
    property real radius: parent?.radius ?? 0

    anchors.fill: parent
    hoverEnabled: true
    cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor

    Rectangle {
        anchors.fill: parent
        radius: root.radius
        color: Theme.fade(root.colour, root.pressed ? 0.12 : (root.containsMouse ? 0.08 : 0))

        Behavior on color {
            CAnim {}
        }
    }
}
