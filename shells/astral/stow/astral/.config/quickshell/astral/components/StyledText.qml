// Text in the theme's UI family. Everything the shell writes goes through this
// or through Glyph, so a font change in a theme reaches every label at once.

import QtQuick
import qs.lib.services

Text {
    id: root

    color: Theme.c.on_surface
    font.family: Theme.fontMono
    font.pixelSize: Theme.fontSize
    renderType: Text.NativeRendering
    textFormat: Text.PlainText
    verticalAlignment: Text.AlignVCenter
    elide: Text.ElideRight

    Behavior on color {
        CAnim {}
    }
}
