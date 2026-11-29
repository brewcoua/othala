// The time, beside a calendar icon. A click opens the dashboard, which has
// the date and the month.
//
// SystemClock ticks on the minute rather than on a Timer, so the bar is not
// woken once a second to redraw a string that has not changed.

import QtQuick
import Quickshell
import qs.lib
import qs.lib.services
import qs.services
import qs.components
import qs.lib.components

BarPill {
    id: root

    readonly property date now: clock.date

    highlight: Ui.dashboard

    onClicked: Ui.toggle("dashboard")

    SystemClock {
        id: clock

        precision: SystemClock.Minutes
    }

    Glyph {
        text: Icons.calendar
        color: root.highlight ? Theme.c.on_primary : Theme.c.tertiary
    }

    // On a vertical bar the time stacks, hours over minutes: the bar is as
    // wide as an icon and no wider.
    StyledText {
        text: Qt.formatDateTime(root.now, Settings.clock24h ? (Style.vertical ? "HH\nmm" : "HH:mm") : (Style.vertical ? "h\nmm\nAP" : "h:mm AP"))
        horizontalAlignment: Text.AlignHCenter
        font.bold: true
        color: root.highlight ? Theme.c.on_primary : Theme.c.on_surface
    }
}
