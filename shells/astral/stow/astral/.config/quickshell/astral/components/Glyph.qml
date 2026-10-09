// An icon: a Material Symbols Rounded ligature, named in components/Icons.qml.
//
// The font is drawn on a square em box, so centring the Text centres the ink —
// the Nerd Font glyphs it replaces sat high or low next to UI text. `fill`
// animates between outlined and filled; the grade thins strokes on dark
// surfaces, where light-on-dark makes them theme heavier than they are.

import QtQuick
import qs.lib.services
import qs.services

Text {
    id: root

    property real fill: 0

    color: Theme.c.on_surface
    font.family: Style.iconFont
    font.pixelSize: Style.iconSize
    font.variableAxes: ({
            "FILL": root.fill.toFixed(1),
            "GRAD": Theme.dark ? -25 : 0,
            "opsz": root.fontInfo.pixelSize,
            "wght": root.fontInfo.weight
        })
    renderType: Text.NativeRendering
    textFormat: Text.PlainText
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter

    Behavior on color {
        CAnim {}
    }

    Behavior on fill {
        Anim {
            duration: Style.anim.durations.small
        }
    }
}
