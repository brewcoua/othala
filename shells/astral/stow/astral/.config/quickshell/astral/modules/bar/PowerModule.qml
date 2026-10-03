// The session menu's button: lock, suspend, log out, reboot, power off.

import QtQuick
import qs.services
import qs.components

BarPill {
    highlight: Ui.session

    onClicked: Ui.toggle("session")

    Glyph {
        text: Icons.power
        color: Ui.session ? Look.c.on_primary : Look.c.error
    }
}
