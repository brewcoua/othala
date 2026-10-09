// A mark from a text font, such as the Arch logo in the Nerd Font, sized and
// centred by its ink. Those fonts draw each mark at whatever size and
// height its designer chose, so the same pixel size gives a different
// size per mark, and centring the text does not centre the mark. This
// measures the ink and fits it to what a Symbol of `size` draws
// (Style.ink), in a box of `size`, so it stands among Glyphs as one of them.

import QtQuick
import qs.lib.services
import qs.services

Item {
    id: root

    property string text: ""
    property color color: Theme.c.on_surface
    property real size: Style.iconSize

    // Measured once at a large size, where rounding does not distort it.
    readonly property rect bounds: probe.tightBoundingRect
    readonly property real factor: Math.max(root.bounds.width, root.bounds.height) > 0 ? Style.ink(root.size) / Math.max(root.bounds.width, root.bounds.height) : 0

    implicitWidth: root.size
    implicitHeight: root.size

    TextMetrics {
        id: probe

        font.family: Theme.fontMono
        font.pixelSize: 100
        text: root.text
    }

    // tightBoundingRect is relative to the baseline, so the ink's top in the
    // label is its baseline less the rect's (negative) y.
    Text {
        id: label

        x: (root.width - root.bounds.width * root.factor) / 2 - root.bounds.x * root.factor
        y: (root.height - root.bounds.height * root.factor) / 2 - (label.baselineOffset + root.bounds.y * root.factor)
        text: root.text
        color: root.color
        font.family: Theme.fontMono
        font.pixelSize: Math.max(1, 100 * root.factor)
        renderType: Text.NativeRendering
        textFormat: Text.PlainText

        Behavior on color {
            CAnim {}
        }
    }
}
