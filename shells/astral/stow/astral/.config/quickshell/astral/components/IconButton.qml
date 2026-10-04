// A round button holding one icon. `filled` puts it on the primary colour,
// for the one action in a group that matters most; `fill` fills the glyph
// without it.

import QtQuick
import qs.services

Rectangle {
    id: root

    property string icon: ""
    property bool filled: false
    property real fill: root.filled ? 1 : 0
    property real size: Theme.iconSize + 2 * Theme.padding.small

    signal clicked

    readonly property color foreground: root.filled ? Theme.c.on_primary : Theme.c.on_surface

    implicitWidth: root.size
    implicitHeight: root.size
    radius: Math.min(root.height / 2, Theme.rounding.normal)
    color: root.filled ? Theme.c.primary : "transparent"
    opacity: root.enabled ? 1 : 0.4

    Behavior on color {
        CAnim {}
    }

    Glyph {
        anchors.centerIn: parent
        text: root.icon
        fill: root.fill
        color: root.foreground
        font.pixelSize: Math.round(root.size * 0.55)
    }

    StateLayer {
        colour: root.foreground
        onClicked: root.clicked()
    }
}
