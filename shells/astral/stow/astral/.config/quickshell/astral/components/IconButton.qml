// A round button holding one icon. `filled` puts it on the primary colour,
// for the one action in a group that matters most.

import QtQuick
import qs.services

Rectangle {
    id: root

    property string icon: ""
    property bool filled: false
    property real size: Look.iconSize + 2 * Look.padding.small

    signal clicked

    readonly property color foreground: root.filled ? Look.c.on_primary : Look.c.on_surface

    implicitWidth: root.size
    implicitHeight: root.size
    radius: Math.min(root.height / 2, Look.rounding.normal)
    color: root.filled ? Look.c.primary : "transparent"
    opacity: root.enabled ? 1 : 0.4

    Behavior on color {
        CAnim {}
    }

    Glyph {
        anchors.centerIn: parent
        text: root.icon
        fill: root.filled ? 1 : 0
        color: root.foreground
        font.pixelSize: Math.round(root.size * 0.55)
    }

    StateLayer {
        colour: root.foreground
        onClicked: root.clicked()
    }
}
