// One monitor's name, large, in its middle, while Identify lasts, and with
// Keep and Revert while an apply waits to be kept, so a screen gone black
// does not leave the choice out of reach. Never on the monitor showing the
// displays settings, which say all of this themselves.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Rectangle {
    id: root

    required property string output
    property bool hostsSettings: false

    readonly property var info: Monitors.list.find(m => m.name === root.output) ?? null
    readonly property bool wanted: (Monitors.identify || Monitors.confirming) && !root.hostsSettings

    implicitWidth: Math.max(layout.implicitWidth, Theme.fontSize * 18) + 2 * Style.padding.large * 2
    implicitHeight: layout.implicitHeight + 2 * Style.padding.large * 2
    radius: Style.rounding.large
    color: Theme.c.surface
    border.width: Monitors.selected === root.output ? 3 : 0
    border.color: Theme.c.primary
    opacity: root.wanted ? 1 : 0
    visible: root.opacity > 0

    Behavior on opacity {
        Anim {
            duration: Style.anim.durations.small
        }
    }

    ColumnLayout {
        id: layout

        anchors.centerIn: parent
        spacing: Style.spacing.small

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            text: root.output
            font.pixelSize: Style.fontSizes.extraLarge * 2
            font.bold: true
            color: Theme.c.primary
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            text: root.info?.description ?? ""
            color: Theme.c.on_surface_dim
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            text: root.info ? [root.info.width + "×" + root.info.height + " at " + root.info.refreshRate.toFixed(0) + " Hz"].concat(root.output === Theme.primaryScreen?.name ? ["primary"] : []).join(" · ") : ""
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: Style.spacing.normal
            visible: Monitors.confirming
            text: "Keep these settings? Reverting in " + Monitors.countdown + " s"
        }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            visible: Monitors.confirming
            spacing: Style.spacing.small

            Chip {
                glyph: Icons.undo
                text: "Revert"
                onClicked: Monitors.revert()
            }

            Chip {
                glyph: Icons.check
                text: "Keep"
                selected: true
                onClicked: Monitors.keep()
            }
        }
    }
}
