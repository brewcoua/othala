// One monitor's name, large, in its middle: on every monitor but the one
// showing the displays settings while they are open, on all of them while
// Identify lasts, and with Keep and Revert while an apply waits to be kept,
// so a screen gone black does not leave the choice out of reach.

import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components

Rectangle {
    id: root

    required property string output
    // This monitor shows the settings, which say all of this themselves.
    property bool hostsSettings: false

    readonly property var info: Monitors.list.find(m => m.name === root.output) ?? null
    readonly property bool wanted: (Monitors.identify || Monitors.confirming || Ui.displays) && !root.hostsSettings

    implicitWidth: Math.max(layout.implicitWidth, Theme.fontSize * 18) + 2 * Theme.padding.large * 2
    implicitHeight: layout.implicitHeight + 2 * Theme.padding.large * 2
    radius: Theme.rounding.large
    color: Theme.c.surface
    border.width: Monitors.selected === root.output ? 3 : 0
    border.color: Theme.c.primary
    opacity: root.wanted ? 1 : 0
    visible: root.opacity > 0

    Behavior on opacity {
        Anim {
            duration: Theme.anim.durations.small
        }
    }

    ColumnLayout {
        id: layout

        anchors.centerIn: parent
        spacing: Theme.spacing.small

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            text: root.output
            font.pixelSize: Theme.fontSizes.extraLarge * 2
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
            Layout.topMargin: Theme.spacing.normal
            visible: Monitors.confirming
            text: "Keep these settings? Reverting in " + Monitors.countdown + " s"
        }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            visible: Monitors.confirming
            spacing: Theme.spacing.small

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
