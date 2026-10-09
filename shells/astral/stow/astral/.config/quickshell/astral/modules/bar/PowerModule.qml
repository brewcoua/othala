// The way to the session actions: lock, suspend, log out, reboot, power off.
// A click opens the control centre beside it, where they sit at the foot.
// The session key (shell.qml) opens the same with the keyboard on them.

import QtQuick
import qs.lib.services
import qs.components
import qs.lib.components

BarPill {
    id: root

    onClicked: Ui.togglePopout("control", root, "", false)

    Glyph {
        text: Icons.power
        color: root.highlight ? Theme.c.on_primary : Theme.c.error
    }
}
