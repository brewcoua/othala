// The notification centre: everything still tracked, one group per
// application, the one heard from last on top.
//
// Opened from the bell or with its key; closed with Escape or by clicking away. A group shows its newest three
// until expanded. Dismissing here closes the notification for good, which is
// what the sender is told: a notification area that silently drops them
// leaves applications believing they are still on screen.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

// Hangs from the frame's right edge, or the left one when the bar is on the
// right (modules/drawers/Drawers.qml), which sizes it from these implicit sizes and draws its background.
Item {
    id: root

    property real maxHeight: 0
    // The edge it hangs from, which cleared groups leave by.
    property string side: "right"
    // Notifications a group shows before it is expanded.
    readonly property int preview: 3
    // Clear all sweeps the groups out one after another, top first, and
    // dismisses everything once the last has left.
    property bool clearing: false
    readonly property int stagger: 50

    implicitWidth: Math.round(Theme.fontSize * 34)
    implicitHeight: Math.min(root.maxHeight, header.height + Math.max(list.contentHeight, empty.implicitHeight) + 3 * Style.padding.large)

    Behavior on implicitHeight {
        Anim {
            duration: Style.anim.durations.small
        }
    }

    Keys.onEscapePressed: Ui.closeAll()

    function clear(): void {
        root.clearing = true;
        sweep.interval = Notifs.groups.length * root.stagger + Style.anim.durations.small;
        sweep.restart();
    }

    Timer {
        id: sweep

        onTriggered: {
            Notifs.clear();
            root.clearing = false;
        }
    }

    RowLayout {
        id: header

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: Style.padding.large
        spacing: Style.spacing.small

        StyledText {
            Layout.fillWidth: true
            text: Notifs.count === 0 ? "Notifications" : (Notifs.count + (Notifs.count === 1 ? " notification" : " notifications"))
            font.bold: true
        }

        IconButton {
            icon: Icons.dnd
            filled: Notifs.dnd
            onClicked: Notifs.dnd = !Notifs.dnd
        }

        Chip {
            visible: Notifs.count > 0
            enabled: !root.clearing
            text: "Clear all"
            onClicked: root.clear()
        }
    }

    ListView {
        id: list

        anchors.top: header.bottom
        anchors.topMargin: Style.padding.large
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Style.padding.large

        clip: true
        spacing: Style.spacing.normal
        boundsBehavior: Flickable.StopAtBounds

        // Application names, which compare by value, so a new notification
        // grows its group instead of rebuilding the list.
        model: ScriptModel {
            values: Notifs.groups.map(g => g.app)
        }

        add: Transition {
            Anim {
                property: "opacity"
                from: 0
                to: 1
                duration: Style.anim.durations.small
            }
        }

        // Also finishes the fade in: a group displaced while still fading in
        // would otherwise stop where the add transition was interrupted.
        displaced: Transition {
            Anim {
                property: "y"
            }

            Anim {
                property: "opacity"
                to: 1
                duration: Style.anim.durations.small
            }
        }

        delegate: Item {
            id: group

            required property int index
            required property string modelData

            readonly property var info: Notifs.groups.find(g => g.app === group.modelData) ?? {
                "icon": "",
                "notifications": []
            }
            property bool expanded: false
            readonly property var notifications: group.info.notifications
            readonly property int hidden: Math.max(0, group.notifications.length - root.preview)

            width: list.width
            implicitHeight: column.implicitHeight

            // The sweep, top group first.
            SequentialAnimation {
                running: root.clearing

                PauseAnimation {
                    duration: Math.max(0, group.index) * root.stagger
                }

                Anim {
                    target: column
                    property: "x"
                    to: (list.width + Style.padding.large) * (root.side === "right" ? 1 : -1)
                    curve: "emphasizedAccel"
                    duration: Style.anim.durations.small
                }
            }

            Column {
                id: column

                width: parent.width
                spacing: Style.spacing.small

                RowLayout {
                    width: parent.width
                    spacing: Style.spacing.small

                    IconImage {
                        implicitSize: Style.ink(Style.iconSizes.normal)
                        source: Quickshell.iconPath(group.info.icon, true)
                        visible: source.toString() !== ""
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: group.modelData
                        font.weight: Font.Medium
                    }

                    // How many it holds, and the way to the rest of them.
                    Chip {
                        visible: group.notifications.length > 1
                        text: group.notifications.length + ""
                        glyph: group.hidden > 0 ? (group.expanded ? Icons.collapse : Icons.expand) : ""
                        enabled: group.hidden > 0
                        onClicked: group.expanded = !group.expanded
                    }

                    IconButton {
                        icon: Icons.close
                        glyphSize: Style.iconSizes.small
                        onClicked: Notifs.dismissApp(group.modelData)
                    }
                }

                Repeater {
                    model: ScriptModel {
                        values: group.expanded ? group.notifications : group.notifications.slice(0, root.preview)
                    }

                    delegate: NotificationCard {
                        id: entry

                        required property var modelData

                        width: column.width
                        notification: entry.modelData
                        showApp: false

                        onDismissed: Notifs.dismiss(entry.modelData)
                    }
                }
            }
        }
    }

    Column {
        id: empty

        anchors.top: header.bottom
        anchors.topMargin: Style.padding.large
        anchors.horizontalCenter: parent.horizontalCenter
        visible: Notifs.count === 0
        spacing: Style.spacing.small
        bottomPadding: Style.padding.large

        Glyph {
            anchors.horizontalCenter: parent.horizontalCenter
            text: Notifs.dnd ? Icons.dnd : Icons.bell
            color: Theme.c.on_surface_dim
            font.pixelSize: Style.iconSizes.large
        }

        StyledText {
            anchors.horizontalCenter: parent.horizontalCenter
            text: Notifs.dnd ? "Do not disturb: only critical ones pop up" : "Nothing new"
            color: Theme.c.on_surface_dim
        }
    }
}
