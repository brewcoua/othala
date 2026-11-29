// A round button holding one icon. `filled` puts it on the primary colour,
// for the one action in a group that matters most; `fill` fills the glyph
// without it, and `foreground` recolours it for whatever it sits on. The icon is one of Style.iconSizes whatever the button's
// `size`, so buttons of different sizes still show matching icons.

import QtQuick
import qs.lib.services
import qs.services

Rectangle {
    id: root

    property string icon: ""
    property bool filled: false
    property real fill: root.filled ? 1 : 0
    property real glyphSize: Style.iconSizes.normal
    property real size: root.glyphSize + 2 * Style.padding.small

    signal clicked

    property color foreground: root.filled ? Theme.c.on_primary : Theme.c.on_surface

    implicitWidth: root.size
    implicitHeight: root.size
    radius: Math.min(root.height / 2, Style.rounding.normal)
    color: root.filled ? Theme.c.primary : "transparent"
    opacity: root.enabled ? 1 : 0.4

    Behavior on color {
        CAnim {}
    }

    // Filled and centred by its own alignment: centerIn truncates the
    // glyph's fractional width, which lands it a pixel right in an odd
    // button.
    Glyph {
        anchors.fill: parent
        text: root.icon
        fill: root.fill
        color: root.foreground
        font.pixelSize: root.glyphSize
    }

    StateLayer {
        colour: root.foreground
        onClicked: root.clicked()
    }
}
