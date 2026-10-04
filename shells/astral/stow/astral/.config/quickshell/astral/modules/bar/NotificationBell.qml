// Unread notifications, and the way into the centre.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    highlight: Ui.centre

    onClicked: Ui.toggle("centre")
    onRightClicked: Notifs.clear()

    Glyph {
        text: Icons.bell
        color: Ui.centre ? Theme.c.on_primary : (Notifs.count > 0 ? Theme.c.accent : Theme.c.on_surface_dim)
    }

    StyledText {
        visible: Notifs.count > 0
        text: Notifs.count
        color: Ui.centre ? Theme.c.on_primary : Theme.c.on_surface
    }
}
