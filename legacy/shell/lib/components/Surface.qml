// A panel: the theme's surface colour, radius and border, in one place.
//
// `level` picks how far the surface sits from the background: 0 is the bar
// itself, 1 a widget on it, 2 something floating over everything. Nesting
// these rather than hand-picking colours is what keeps a light theme readable
// without a second set of rules.

import QtQuick
import qs.lib.services
import qs.services

Rectangle {
    id: root

    property int level: 1
    property bool active: false

    readonly property var levelColour: [Theme.c.surface, Theme.c.surface_alt, Theme.c.overlay]

    color: root.levelColour[Math.max(0, Math.min(2, root.level))]
    radius: root.level === 0 ? 0 : Style.innerRadius()
    border.width: root.level === 0 ? 0 : Theme.border
    border.color: root.active ? Theme.c.border_active : Theme.c.border

    Behavior on color {
        CAnim {}
    }

    Behavior on border.color {
        CAnim {}
    }
}
