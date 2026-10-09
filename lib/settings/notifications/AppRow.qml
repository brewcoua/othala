// One application in the notification settings: its icon, its name and
// whether its toasts show.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets
import qs.lib.components
import qs.lib.services
import qs.services

Rectangle {
    id: root

    property string app: ""
    property string icon: ""
    property bool shown: true

    signal toggled(bool on)

    implicitHeight: Math.max(Style.iconSize * 2, row.implicitHeight + 2 * Style.padding.small)
    radius: Style.rounding.small
    color: "transparent"

    RowLayout {
        id: row

        anchors.fill: parent
        anchors.leftMargin: Style.padding.normal
        anchors.rightMargin: Style.padding.normal
        spacing: Style.spacing.normal

        IconImage {
            implicitSize: Style.ink(Style.iconSizes.normal)
            source: Quickshell.iconPath(root.icon, true)
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0

            StyledText {
                Layout.fillWidth: true
                text: root.app
            }

            StyledText {
                text: "Show popups"
                font.pixelSize: Style.fontSizes.small
                color: Theme.c.on_surface_dim
            }
        }

        Switch {
            checked: root.shown
            onToggled: on => root.toggled(on)
        }
    }
}
