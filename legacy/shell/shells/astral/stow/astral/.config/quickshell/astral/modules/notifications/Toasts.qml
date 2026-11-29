// Notification toasts.
//
// A stack hanging from the frame's right edge (the left one when the bar is
// on the right), where the centre opens (modules/drawers/Drawers.qml), which hides them while the centre is open.
// The window takes no keyboard focus for them, so a toast never steals a
// keystroke; it draws over whatever is there and goes away again.
//
// Each toast times itself out, holding while the pointer is on it. A critical
// notification has no timeout at all and stays until it is dismissed, which
// is the one case where covering part of the screen is the correct
// behaviour. A toast slides in from the edge and out again; the ScriptModel
// turns each change to Notifs.popups into one insertion or removal, so the
// ones that stay keep their place instead of being rebuilt.

import QtQuick
import Quickshell
import qs.lib.services
import qs.services
import qs.lib.components

Item {
    id: root

    // The edge it hangs from, which toasts slide in from.
    property string side: "right"

    implicitWidth: Math.round(Theme.fontSize * 30)
    implicitHeight: list.contentHeight + 2 * Style.padding.normal

    Behavior on implicitHeight {
        Anim {
            curve: "emphasized"
        }
    }

    ListView {
        id: list

        anchors.fill: parent
        anchors.margins: Style.padding.normal
        spacing: Style.spacing.small
        interactive: false

        model: ScriptModel {
            values: Notifs.popups
        }

        add: Transition {
            Anim {
                property: "x"
                from: root.side === "right" ? list.width : -list.width
                to: 0
            }
        }

        remove: Transition {
            Anim {
                property: "opacity"
                to: 0
                curve: "standardAccel"
                duration: Style.anim.durations.small
            }
        }

        // Also finishes the slide in: a toast displaced while still sliding
        // would otherwise stop where the add transition was interrupted.
        displaced: Transition {
            Anim {
                property: "y"
            }

            Anim {
                property: "x"
                to: 0
            }
        }

        delegate: NotificationCard {
            id: toast

            required property var modelData

            width: list.width
            notification: toast.modelData
            timeout: Notifs.timeout(toast.modelData)

            onDismissed: Notifs.dismiss(toast.modelData)
            onExpired: Notifs.dismissPopup(toast.modelData)
        }
    }
}
