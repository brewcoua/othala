// The battery, where there is one, and the power profiles.

import QtQuick
import QtQuick.Layouts
import Quickshell.Services.UPower
import qs.lib.services
import qs.services
import qs.lib.components

ColumnLayout {
    id: root

    readonly property var order: Power.hasPerformance ? [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance] : [PowerProfile.PowerSaver, PowerProfile.Balanced]

    spacing: Style.spacing.normal

    RowLayout {
        visible: Battery.present
        spacing: Style.spacing.small

        Glyph {
            text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
            color: Battery.low ? Theme.c.error : Theme.c.primary
        }

        StyledText {
            text: Math.round(Battery.percentage) + "%"
            font.bold: true
        }

        StyledText {
            Layout.fillWidth: true
            text: Battery.timeText()
            color: Theme.c.on_surface_dim
            elide: Text.ElideRight
        }
    }

    RowLayout {
        spacing: Style.spacing.small

        StyledText {
            text: "Profile"
            font.bold: true
        }

        StyledText {
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignRight
            text: PowerProfile.toString(Power.profile)
            color: Theme.c.on_surface_dim
        }
    }

    // Saver to performance, left to right, the icon in the fill following.
    Slider {
        Layout.fillWidth: true
        steps: root.order.length - 1
        value: Math.max(0, root.order.indexOf(Power.profile)) / steps
        icon: Power.profile === PowerProfile.PowerSaver ? Icons.powerSaver : (Power.profile === PowerProfile.Performance ? Icons.performance : Icons.balanced)
        onMoved: v => {
            const profile = root.order[Math.round(v * steps)];
            if (profile !== Power.profile)
                Power.setProfile(profile);
        }
    }
}
