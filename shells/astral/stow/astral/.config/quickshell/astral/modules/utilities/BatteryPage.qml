// The battery, where there is one, and the power profiles.

import QtQuick
import QtQuick.Layouts
import Quickshell.Services.UPower
import qs.services
import qs.components

ColumnLayout {
    id: root

    readonly property var order: Power.hasPerformance ? [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance] : [PowerProfile.PowerSaver, PowerProfile.Balanced]

    spacing: Theme.spacing.normal

    RowLayout {
        visible: Battery.present
        spacing: Theme.spacing.small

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
        spacing: Theme.spacing.small

        Repeater {
            model: root.order

            Chip {
                required property int modelData

                Layout.fillWidth: true
                glyph: modelData === PowerProfile.PowerSaver ? Icons.powerSaver : (modelData === PowerProfile.Performance ? Icons.performance : Icons.balanced)
                text: PowerProfile.toString(modelData)
                selected: Power.profile === modelData
                onClicked: Power.setProfile(modelData)
            }
        }
    }
}
