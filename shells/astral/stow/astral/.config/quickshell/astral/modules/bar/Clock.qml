// The time, under a calendar icon. Hovering shows the date and the month
// beside the bar (Popouts.qml); a click opens the dashboard.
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

    popout: "clock"

    onClicked: Ui.toggle("dashboard")

    SystemClock {
        id: clock

        precision: SystemClock.Minutes
    }

    Glyph {
        text: Icons.calendar
        color: Theme.c.tertiary
    }

    // Stacked hours over minutes: the bar is as wide as an icon and no wider.
    StyledText {
        text: Qt.formatDateTime(root.now, "HH\nmm")
        horizontalAlignment: Text.AlignHCenter
        font.bold: true
    }
}
