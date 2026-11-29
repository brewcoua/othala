// The distribution's logo, and the way into the launcher. A Nerd Font
// glyph in the theme's mono family: othala only runs on Arch.

import QtQuick
import qs.lib.services
import qs.components
import qs.lib.components

BarPill {
    id: root

    highlight: Ui.launcher

    onClicked: Ui.toggle("launcher")

    Mark {
        text: ""
        color: Ui.launcher ? Theme.c.on_primary : Theme.c.tertiary
    }
}
