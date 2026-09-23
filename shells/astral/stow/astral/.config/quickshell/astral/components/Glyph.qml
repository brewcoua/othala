// An icon, drawn as a Nerd Font glyph in the look's monospace family.
// See components/Icons.qml for why the shell uses glyphs rather than an icon
// theme.

import QtQuick
import qs.services

Text {
    id: root

    color: Look.c.on_surface
    font.family: Look.fontMono
    font.pixelSize: Look.iconSize
    renderType: Text.NativeRendering
    textFormat: Text.PlainText
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter

    Behavior on color {
        ColorAnimation {
            duration: 120
        }
    }
}
