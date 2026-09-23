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

    onClicked: Ui.toggle("centre")

    SystemClock {
        id: clock

        precision: SystemClock.Minutes
    }

    Glyph {
        text: Icons.clock
        color: Look.c.on_surface_dim
    }

    StyledText {
        text: Qt.formatDateTime(root.now, "ddd d MMM  HH:mm")
    }
}
