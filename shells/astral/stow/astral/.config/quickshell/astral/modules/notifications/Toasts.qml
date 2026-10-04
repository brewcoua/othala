// Notification toasts.
//
// A stack hanging from the frame's right edge, where the centre opens
// (modules/drawers/Drawers.qml), which hides them while the centre is open.
// The window takes no keyboard focus for them, so a toast never steals a
// keystroke; it draws over whatever is there and goes away again.
//
// Each toast times itself out. A critical notification has no timeout at all
// and stays until it is dismissed, which is the one case where covering part
// of the screen is the correct behaviour.

import QtQuick
import qs.services
import qs.components

Item {
    id: root

    implicitWidth: Math.round(Theme.fontSize * 30)
    implicitHeight: stack.implicitHeight + 2 * Theme.padding.normal

    Behavior on implicitHeight {
        Anim {
            curve: "emphasized"
        }
    }

    Column {
        id: stack

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Theme.padding.normal
        spacing: Theme.spacing.small

        Repeater {
            model: Notifs.popups

            NotificationCard {
                id: toast

                required property var modelData

                width: stack.width
                notification: toast.modelData

                onDismissed: Notifs.dismiss(toast.modelData)

                Timer {
                    interval: Math.round(Notifs.timeout(toast.modelData) * 1000)
                    running: interval > 0
                    onTriggered: Notifs.dismissPopup(toast.modelData)
                }
            }
        }
    }
}
