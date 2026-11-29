// Charge, and how long it has left.
//
// Absent entirely on a machine with no battery: UPower's display device
// reports no laptop battery there, and an empty module would be a lie.

import QtQuick
import qs.lib.services
import qs.components
import qs.lib.components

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
}
