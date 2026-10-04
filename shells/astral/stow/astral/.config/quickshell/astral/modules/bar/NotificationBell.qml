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
        color: Ui.centre ? Look.c.on_primary : (Notifs.count > 0 ? Look.c.accent : Look.c.on_surface_dim)
    }

    StyledText {
        visible: Notifs.count > 0
        text: Notifs.count
        color: Ui.centre ? Look.c.on_primary : Look.c.on_surface
    }
}
