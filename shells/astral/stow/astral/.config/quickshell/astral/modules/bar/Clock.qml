// Date and time.
//
// SystemClock ticks on the minute rather than on a Timer, so the bar is not
// woken once a second to redraw a string that has not changed.

import QtQuick
import Quickshell
import qs.services
import qs.components

BarPill {
    id: root

    readonly property date now: clock.date

    onClicked: Ui.toggle("dashboard")

    SystemClock {
        id: clock

        precision: SystemClock.Minutes
    }

    Glyph {
        visible: !Theme.vertical
        text: Icons.clock
        color: Theme.c.on_surface_dim
    }

    // Stacked hours over minutes on a vertical bar, which is as wide as an
    // icon and no wider.
    StyledText {
        text: Qt.formatDateTime(root.now, Theme.vertical ? "HH\nmm" : "ddd d MMM HH:mm")
        horizontalAlignment: Text.AlignHCenter
        font.bold: Theme.vertical
    }
}
