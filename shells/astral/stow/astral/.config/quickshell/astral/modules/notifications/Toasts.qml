// Notification toasts.
//
// A column under the bar on the focused monitor's side of the screen. The
// window takes no keyboard focus and no exclusive zone, so a toast never
// moves a tiled window; it draws over whatever is there and goes away again.
//
// Each toast times itself out. A critical notification has no timeout at all
// and stays until it is dismissed, which is the one case where covering part
// of the screen is the correct behaviour.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

PanelWindow {
    id: root

    visible: Notifs.hasPopups

    WlrLayershell.namespace: "astral-notifications"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    color: "transparent"

    // Two anchors, so nothing is reserved and no tiled window moves. The
    // compositor already keeps the toast clear of the bar's exclusive zone,
    // which is why there is no bar-sized margin here.
    anchors {
        top: Look.barAnchor !== "bottom"
        bottom: Look.barAnchor === "bottom"
        right: true
    }

    margins {
        top: Look.gap
        bottom: Look.gap
        right: Look.gap
    }

    implicitWidth: Math.min(420, Math.round(root.screen.width / 3))
    implicitHeight: Math.max(1, stack.implicitHeight)

    Column {
        id: stack

        width: parent.width
        spacing: Look.gap

        Repeater {
            model: Notifs.popups

            NotificationCard {
                id: toast

                required property var modelData

                width: stack.width
                notification: toast.modelData

                onDismissed: Notifs.dismiss(toast.modelData)

                opacity: 0
                Component.onCompleted: toast.opacity = 1

                Behavior on opacity {
                    NumberAnimation {
                        duration: 160
                    }
                }

                Timer {
                    id: life

                    interval: Math.round(Notifs.timeout(toast.modelData) * 1000)
                    running: life.interval > 0
                    onTriggered: Notifs.dismissPopup(toast.modelData)
                }
            }
        }
    }
}
