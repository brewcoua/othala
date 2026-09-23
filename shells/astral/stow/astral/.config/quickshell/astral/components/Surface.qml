// A panel: the look's surface colour, radius and border, in one place.
//
// `level` picks how far the surface sits from the background: 0 is the bar
// itself, 1 a widget on it, 2 something floating over everything. Nesting
// these rather than hand-picking colours is what keeps a light look readable
// without a second set of rules.

import QtQuick
import qs.services

Rectangle {
    id: root

    property int level: 1
    property bool active: false

    readonly property var levelColour: [Look.c.surface, Look.c.surface_alt, Look.c.overlay]

    color: root.levelColour[Math.max(0, Math.min(2, root.level))]
    radius: root.level === 0 ? 0 : Look.innerRadius()
    border.width: root.level === 0 ? 0 : Look.border
    border.color: root.active ? Look.c.border_active : Look.c.border

    Behavior on color {
        ColorAnimation {
            duration: 120
        }
    }

    Behavior on border.color {
        ColorAnimation {
            duration: 120
        }
    }
}
