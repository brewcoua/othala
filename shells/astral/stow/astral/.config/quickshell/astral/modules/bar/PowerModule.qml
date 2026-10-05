// The session actions: lock, suspend, log out, reboot, power off, in a
// popout beside the bar (Popouts.qml). Hovering shows them; a click or the
// session key (Ui.session) pins them, on the focused monitor's bar.

import QtQuick
import Quickshell
import qs.services
import qs.components

BarPill {
    id: root

    highlight: Ui.session
    popout: "power"

    onClicked: Ui.toggle("session")

    Connections {
        target: Ui

        function onSessionChanged(): void {
            if (Ui.session && Hypr.focusedMonitor?.name === root.QsWindow.window?.screen?.name)
                Ui.hoverPopout("power", root, null);
        }
    }

    Glyph {
        text: Icons.power
        color: Ui.session ? Theme.c.on_primary : Theme.c.error
    }
}
