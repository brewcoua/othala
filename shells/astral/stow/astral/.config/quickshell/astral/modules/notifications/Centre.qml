// The notification centre: everything still tracked, newest first.
//
// Opened from the bell or the clock, closed with Escape or by clicking away.
// Dismissing here closes the notification for good, which is what the sender
// is told: a notification area that silently drops them leaves applications
// believing they are still on screen.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

PanelWindow {
    id: root

    visible: Ui.centre

    WlrLayershell.namespace: "astral-centre"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: root.visible ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

    color: "transparent"

    // Covers the whole screen, bar included: this is a modal overlay, and an
    // inset one would leave the bar lit while everything else is dimmed.
    exclusionMode: ExclusionMode.Ignore

    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    // Keys attach to Items, not to the window, so the dismissing MouseArea
    // carries the focus that Escape needs.
    onVisibleChanged: {
        if (root.visible)
            dismiss.forceActiveFocus();
    }

    MouseArea {
        id: dismiss

        anchors.fill: parent
        focus: true
        onClicked: Ui.closeAll()
        Keys.onEscapePressed: Ui.closeAll()
    }

    Rectangle {
        id: panel

        anchors.top: parent.top
        anchors.right: parent.right
        anchors.margins: Look.gap
        anchors.topMargin: Look.barAnchor === "top" ? Look.barSize + Look.gap : Look.gap

        width: Math.min(440, Math.round(parent.width / 3))
        height: Math.min(Math.round(parent.height * 0.7), header.height + list.contentHeight + 3 * Look.pad)

        color: Look.fade(Look.c.surface, Look.alpha)
        radius: Look.radius
        border.width: Look.border
        border.color: Look.c.border

        MouseArea {
            anchors.fill: parent
        }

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
