// The way into the centre, lit by the most urgent notification it has not
// shown yet, with how many are still tracked.

import QtQuick
import Quickshell.Services.Notifications
import qs.lib.services
import qs.components
import qs.lib.components

BarPill {
    id: root

    highlight: Ui.centre

    onClicked: Ui.toggle("centre")
    onRightClicked: Notifs.clear()

    Glyph {
        text: Notifs.dnd ? Icons.bellOff : (Notifs.unreadUrgency >= 0 ? Icons.bellUnread : Icons.bell)
        fill: Notifs.unreadUrgency >= 0 ? 1 : 0
        color: Ui.centre ? Theme.c.on_primary : Notifs.unreadUrgency === NotificationUrgency.Critical ? Theme.c.error : Notifs.unreadUrgency === NotificationUrgency.Normal ? Theme.c.primary : Theme.c.on_surface_dim
    }

    StyledText {
        visible: Notifs.count > 0
        text: Notifs.count
        color: Ui.centre ? Theme.c.on_primary : Theme.c.on_surface
    }
}
