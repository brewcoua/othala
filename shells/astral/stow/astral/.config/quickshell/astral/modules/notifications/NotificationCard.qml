// One notification, as drawn in both the toast stack and the centre.
//
// Body text arrives as Pango-flavoured markup from most senders, so it is
// rendered as styled text; summary is not, because a sender that puts markup
// in a one-line title is doing something the specification does not allow.

import QtQuick
import Quickshell
import Quickshell.Widgets
import Quickshell.Services.Notifications
import qs.services
import qs.components

Rectangle {
    id: root

    required property var notification

    readonly property bool critical: root.notification.urgency === NotificationUrgency.Critical

    signal dismissed

    implicitHeight: body.implicitHeight + 2 * Look.pad
    radius: Look.innerRadius()
    color: Look.c.surface_alt
    border.width: Look.border
    border.color: root.critical ? Look.c.error : Look.c.border

    // Urgency stripe. A critical notification has to be distinguishable at a
    // glance from one that merely arrived.
    Rectangle {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: Look.border
        width: Math.max(2, Look.border * 2)
        radius: width
        color: root.critical ? Look.c.error : Look.c.primary
    }

    IconImage {
        id: appIcon

        anchors.left: parent.left
        anchors.leftMargin: Look.pad * 2
        anchors.top: parent.top
        anchors.topMargin: Look.pad
        implicitSize: Math.round(Look.fontSize * 2)
        source: Quickshell.iconPath(root.notification.appIcon, true)
        visible: appIcon.source !== ""
    }

    Column {
        id: body

        anchors.left: appIcon.visible ? appIcon.right : parent.left
        anchors.leftMargin: Look.pad
        anchors.right: close.left
        anchors.rightMargin: Look.pad
        anchors.verticalCenter: parent.verticalCenter
        spacing: Math.round(Look.pad / 2)

        StyledText {
            width: parent.width
            text: root.notification.summary
            font.bold: true
            wrapMode: Text.Wrap
            elide: Text.ElideNone
            maximumLineCount: 2
        }

        StyledText {
            id: message

            width: parent.width
            visible: message.text.length > 0
            text: root.notification.body
            textFormat: Text.StyledText
            color: Look.c.on_surface_dim
            wrapMode: Text.Wrap
            elide: Text.ElideNone
            maximumLineCount: 6
        }

        Row {
            spacing: Look.pad
            visible: root.notification.actions.length > 0

            Repeater {
                model: root.notification.actions

                Rectangle {
                    id: action

                    required property var modelData

                    implicitWidth: label.implicitWidth + 2 * Look.pad
                    implicitHeight: label.implicitHeight + Look.pad
                    radius: Look.innerRadius()
                    color: hover.containsMouse ? Look.c.primary : Look.c.overlay

                    StyledText {
                        id: label

                        anchors.centerIn: parent
                        text: action.modelData.text
                        color: hover.containsMouse ? Look.c.on_primary : Look.c.on_surface
                    }

                    MouseArea {
                        id: hover

                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: action.modelData.invoke()
                    }
                }
            }
        }
    }

    Glyph {
        id: close

        anchors.right: parent.right
        anchors.rightMargin: Look.pad
        anchors.top: parent.top
        anchors.topMargin: Look.pad

        text: Icons.close
        color: closeArea.containsMouse ? Look.c.error : Look.c.on_surface_dim

        MouseArea {
            id: closeArea

            anchors.fill: parent
            anchors.margins: -Look.pad / 2
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: root.dismissed()
        }
    }
}
