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

    implicitHeight: Math.max(body.implicitHeight, appIcon.implicitSize, close.height) + 2 * Theme.padding.normal
    radius: Theme.rounding.normal
    color: Theme.layer(2)
    border.width: root.critical ? Math.max(1, Theme.border) : 0
    border.color: Theme.c.error

    IconImage {
        id: appIcon

        anchors.left: parent.left
        anchors.leftMargin: Theme.padding.normal
        anchors.top: parent.top
        anchors.topMargin: Theme.padding.normal
        implicitSize: Math.round(Theme.iconSize * 1.6)
        source: Quickshell.iconPath(root.notification.appIcon, true)
        visible: appIcon.source !== ""
    }

    Column {
        id: body

        anchors.left: appIcon.visible ? appIcon.right : parent.left
        anchors.leftMargin: Theme.padding.normal
        anchors.right: close.left
        anchors.rightMargin: Theme.spacing.small
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.padding.small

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
            color: Theme.c.on_surface_dim
            wrapMode: Text.Wrap
            elide: Text.ElideNone
            maximumLineCount: 6
        }

        Row {
            topPadding: Theme.padding.small
            spacing: Theme.spacing.small
            visible: root.notification.actions.length > 0

            Repeater {
                model: root.notification.actions

                Rectangle {
                    id: action

                    required property var modelData

                    implicitWidth: label.implicitWidth + 2 * Theme.padding.larger
                    implicitHeight: label.implicitHeight + 2 * Theme.padding.small
                    radius: Theme.rounding.full
                    color: Theme.layer(4)

                    StyledText {
                        id: label

                        anchors.centerIn: parent
                        text: action.modelData.text
                    }

                    StateLayer {
                        onClicked: action.modelData.invoke()
                    }
                }
            }
        }
    }

    IconButton {
        id: close

        anchors.right: parent.right
        anchors.rightMargin: Theme.padding.small
        anchors.top: parent.top
        anchors.topMargin: Theme.padding.small

        icon: Icons.close
        size: Math.round(Theme.iconSize * 1.4)
        onClicked: root.dismissed()
    }
}
