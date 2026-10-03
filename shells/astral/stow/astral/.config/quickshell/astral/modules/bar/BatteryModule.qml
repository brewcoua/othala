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
            return Look.c.success;
        if (Battery.critical)
            return Look.c.error;
        if (Battery.low)
            return Look.c.warning;
        return Look.c.on_surface;
    }

    Glyph {
        text: Battery.charging ? Icons.charging : Icons.battery(root.percent)
        color: root.tone
    }

    StyledText {
        visible: !Look.vertical
        text: root.percent + "%"
        color: root.tone
    }

    StyledText {
        id: remaining

        visible: !Look.vertical && remaining.text.length > 0
        text: Battery.timeText()
        color: Look.c.on_surface_dim
    }
}
