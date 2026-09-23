// Text in the look's UI family. Everything the shell writes goes through this
// or through Glyph, so a font change in a look reaches every label at once.

import QtQuick
import qs.services

Text {
    id: root

    color: Look.c.on_surface
    font.family: Look.fontUi
    font.pixelSize: Look.fontSize
    renderType: Text.NativeRendering
    textFormat: Text.PlainText
    verticalAlignment: Text.AlignVCenter
    elide: Text.ElideRight

    Behavior on color {
        ColorAnimation {
            duration: 120
        }
    }
}
