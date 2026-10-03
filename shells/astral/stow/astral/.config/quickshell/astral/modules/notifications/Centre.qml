// The notification centre: everything still tracked, newest first.
//
// Opened from the bell or the clock, closed with Escape or by clicking away.
// Dismissing here closes the notification for good, which is what the sender
// is told: a notification area that silently drops them leaves applications
// believing they are still on screen.

import QtQuick
import qs.services
import qs.components

// Hangs from the frame's right edge (modules/drawers/Drawers.qml), which
// sizes it from these implicit sizes and draws its background.
Item {
    id: root

    property real maxHeight: 0

    implicitWidth: 440
    implicitHeight: Math.min(root.maxHeight, header.height + list.contentHeight + 3 * Look.pad)

    Keys.onEscapePressed: Ui.closeAll()

    Item {
        id: panel

        anchors.fill: parent

        Item {
            id: header

            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: Look.pad
            height: Math.round(Look.fontSize * 2.2)

            StyledText {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: Notifs.count === 0 ? "No notifications" : (Notifs.count + (Notifs.count === 1 ? " notification" : " notifications"))
                font.bold: true
            }

            StyledText {
                id: clear

                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                visible: Notifs.count > 0
                text: "Clear all"
                color: clearArea.containsMouse ? Look.c.error : Look.c.on_surface_dim

                MouseArea {
                    id: clearArea

                    anchors.fill: parent
                    anchors.margins: -Look.pad / 2
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: Notifs.clear()
                }
            }
        }

        ListView {
            id: list

            anchors.top: header.bottom
            anchors.topMargin: Look.pad
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: Look.pad

            clip: true
            spacing: Look.gap
            verticalLayoutDirection: ListView.BottomToTop
            model: Notifs.history

            delegate: NotificationCard {
                id: entry

                required property var modelData

                width: list.width
                notification: entry.modelData

                onDismissed: Notifs.dismiss(entry.modelData)
            }
        }
    }
}
