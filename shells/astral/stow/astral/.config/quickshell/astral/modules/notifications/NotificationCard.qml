// One notification, as drawn in both the toast stack and the centre.
//
// Body text arrives as Pango-flavoured markup from most senders, so it is
// rendered as styled text; summary is not, because a sender that puts markup
// in a one-line title is doing something the specification does not allow.
//
// Swiping it sideways past a third of its width dismisses it; short of that
// it springs back. The body shows two lines until expanded. A toast passes
// `timeout`: the bar along its foot runs down, holds while the pointer is
// on the card, and `expired` fires when it is empty.

import QtQuick
import Quickshell
import Quickshell.Widgets
import Quickshell.Services.Notifications
import qs.lib.services
import qs.services
import qs.lib.components

Item {
    id: root

    required property var notification
    // The centre names the application once per group, a toast on itself.
    property bool showApp: true
    // Seconds before `expired`; zero for never.
    property real timeout: 0
    property bool expanded: false

    // What is drawn, held once the notification is gone: a sender closing
    // its own destroys the object while the toast is still fading out.
    property int nid
    property string appName
    property string appIcon
    property string image
    property string summary
    property string body
    property int urgency

    Binding {
        root.nid: root.notification?.id ?? root.nid
        root.appName: root.notification?.appName ?? root.appName
        root.appIcon: root.notification ? Notifs.icon(root.notification) : root.appIcon
        root.image: root.notification?.image ?? root.image
        root.summary: root.notification?.summary ?? root.summary
        root.body: root.notification?.body ?? root.body
        root.urgency: root.notification?.urgency ?? root.urgency
    }

    readonly property bool critical: root.urgency === NotificationUrgency.Critical
    // The action a click on the card itself runs, by the specification's
    // name for it; it gets no button of its own.
    readonly property var defaultAction: root.notification?.actions.find(a => a.identifier === "default") ?? null
    readonly property bool hovered: hover.hovered

    signal dismissed
    signal expired

    implicitHeight: card.implicitHeight

    // Out the side it was swiped to, then gone.
    function fling(direction: int): void {
        settle.stop();
        out.to = direction * (root.width + Style.padding.large);
        out.start();
    }

    HoverHandler {
        id: hover
    }

    DragHandler {
        id: swipe

        target: card
        yAxis.enabled: false
        // Clicks and presses on the buttons stay theirs.
        dragThreshold: Style.padding.normal

        onActiveChanged: {
            if (swipe.active)
                return;
            if (Math.abs(card.x) > root.width * 0.3)
                root.fling(card.x > 0 ? 1 : -1);
            else
                settle.start();
        }
    }

    Anim {
        id: settle

        target: card
        property: "x"
        to: 0
        curve: "expressiveFastSpatial"
    }

    Anim {
        id: out

        target: card
        property: "x"
        curve: "emphasizedAccel"
        duration: Style.anim.durations.small
        onFinished: root.dismissed()
    }

    // Clips to its rounding, so the timeout bar follows the corners.
    ClippingRectangle {
        id: card

        width: root.width
        implicitHeight: Math.max(content.implicitHeight, picture.height) + 2 * Style.padding.normal
        opacity: 1 - Math.min(1, Math.abs(card.x) / root.width)
        radius: Style.rounding.normal
        color: root.critical ? Theme.fade(Theme.c.error, 0.16) : Theme.layer(2)
        border.width: root.critical ? Math.max(1, Theme.border) : 0
        border.color: Theme.c.error

        Behavior on implicitHeight {
            Anim {
                duration: Style.anim.durations.small
            }
        }

        // First, so the buttons above it keep their own clicks.
        StateLayer {
            visible: root.defaultAction !== null
            onClicked: root.defaultAction?.invoke()
        }

        // The sender's image when it sends one, with its icon as a badge;
        // otherwise the icon alone.
        Item {
            id: picture

            readonly property bool image: root.image !== ""
            readonly property string icon: Quickshell.iconPath(root.appIcon, true)

            anchors.left: parent.left
            anchors.leftMargin: Style.padding.normal
            anchors.top: parent.top
            anchors.topMargin: Style.padding.normal
            width: Math.round(Style.iconSize * 2)
            height: width
            visible: picture.image || picture.icon !== ""

            ClippingRectangle {
                anchors.fill: parent
                visible: picture.image
                radius: Style.rounding.small
                color: Theme.layer(3)

                Image {
                    anchors.fill: parent
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    source: root.image
                    sourceSize: Qt.size(parent.width, parent.height)
                }
            }

            IconImage {
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                implicitSize: picture.image ? Math.round(parent.width * 0.45) : parent.width
                source: picture.icon
                visible: picture.icon !== ""
            }
        }

        Column {
            id: content

            anchors.left: picture.visible ? picture.right : parent.left
            anchors.leftMargin: Style.padding.normal
            anchors.right: buttons.left
            anchors.rightMargin: Style.spacing.small
            anchors.top: parent.top
            anchors.topMargin: Style.padding.normal
            spacing: Style.padding.small

            StyledText {
                width: parent.width
                text: (root.showApp && root.appName ? root.appName + " · " : "") + Notifs.age(root.nid)
                color: Theme.c.on_surface_dim
                font.pixelSize: Style.fontSizes.small
            }

            StyledText {
                width: parent.width
                text: root.summary
                font.bold: true
                color: root.critical ? Theme.c.error : Theme.c.on_surface
                wrapMode: Text.Wrap
                elide: Text.ElideRight
                maximumLineCount: root.expanded ? 4 : 1
            }

            StyledText {
                id: message

                width: parent.width
                visible: message.text.length > 0
                text: root.body
                textFormat: Text.StyledText
                color: Theme.c.on_surface_dim
                wrapMode: Text.Wrap
                elide: Text.ElideRight
                maximumLineCount: root.expanded ? 12 : 2
                onLinkActivated: link => Qt.openUrlExternally(link)
            }

            Flow {
                width: parent.width
                topPadding: Style.padding.small
                spacing: Style.spacing.small
                visible: actions.count > 0

                Repeater {
                    id: actions

                    model: root.notification?.actions.filter(a => a.identifier !== "default") ?? []

                    Rectangle {
                        id: action

                        required property var modelData

                        implicitWidth: label.implicitWidth + 2 * Style.padding.larger
                        implicitHeight: label.implicitHeight + 2 * Style.padding.small
                        radius: Style.rounding.full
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

        Column {
            id: buttons

            anchors.right: parent.right
            anchors.rightMargin: Style.padding.small
            anchors.top: parent.top
            anchors.topMargin: Style.padding.small

            IconButton {
                icon: Icons.close
                glyphSize: Style.iconSizes.small
                onClicked: root.fling(1)
            }

            // Only when there is more to show, or it is showing.
            IconButton {
                visible: root.expanded || message.truncated
                icon: root.expanded ? Icons.collapse : Icons.expand
                glyphSize: Style.iconSizes.small
                onClicked: root.expanded = !root.expanded
            }
        }

        Rectangle {
            id: remaining

            property real fraction: 1

            anchors.left: parent.left
            anchors.bottom: parent.bottom
            visible: root.timeout > 0
            width: parent.width * remaining.fraction
            height: Math.max(2, Math.round(Style.padding.small / 2))
            color: root.critical ? Theme.c.error : Theme.c.primary
            opacity: 0.6

            NumberAnimation on fraction {
                running: root.timeout > 0
                paused: running && (root.hovered || swipe.active)
                from: 1
                to: 0
                duration: Math.round(root.timeout * 1000)
                onFinished: root.expired()
            }
        }
    }
}
