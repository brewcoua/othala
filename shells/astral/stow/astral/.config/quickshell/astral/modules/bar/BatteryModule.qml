// Charge, and how long it has left.
//
// Absent entirely on a machine with no battery: UPower's display device
// reports no laptop battery there, and an empty module would be a lie.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    visible: Battery.present

    readonly property int percent: Math.round(Battery.percentage)

    readonly property color tone: {
        if (Battery.charging)
            return Theme.c.success;
        if (Battery.critical)
            return Theme.c.error;
        if (Battery.low)
            return Theme.c.warning;
        return Theme.c.on_surface;
    }

    Glyph {
        text: Battery.charging ? Icons.charging : Icons.battery(root.percent)
        color: root.tone
    }

    StyledText {
        visible: !Theme.vertical
        text: root.percent + "%"
        color: root.tone
    }

    StyledText {
        id: remaining

        visible: !Theme.vertical && remaining.text.length > 0
        text: Battery.timeText()
        color: Theme.c.on_surface_dim
    }
}
