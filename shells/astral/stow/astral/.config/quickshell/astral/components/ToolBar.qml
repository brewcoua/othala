// A floating pill of ToolButtons, over content the pointer otherwise acts
// on: the capture overlay's frozen screens, the image viewer's picture.

import QtQuick
import QtQuick.Layouts
import qs.services

Rectangle {
    id: root

    default property alias content: tools.data

    implicitWidth: tools.implicitWidth + 2 * Theme.padding.small
    implicitHeight: tools.implicitHeight + 2 * Theme.padding.small
    radius: Theme.rounding.full
    color: Theme.c.surface
    border.width: Math.max(1, Theme.border)
    border.color: Theme.c.border

    Behavior on opacity {
        Anim {
            duration: Theme.anim.durations.small
        }
    }

    // Keeps the pointer from acting through the bar.
    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
    }

    RowLayout {
        id: tools

        anchors.centerIn: parent
        spacing: Theme.spacing.small / 2
    }
}
