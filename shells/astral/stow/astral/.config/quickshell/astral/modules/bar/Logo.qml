// The distribution's logo, and the way into the launcher. A Nerd Font
// glyph in the theme's mono family: othala only runs on Arch.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    highlight: Ui.launcher

    onClicked: Ui.toggle("launcher")

    StyledText {
        text: ""
        font.pixelSize: Math.round(Theme.iconSize * 1.6)
        color: Ui.launcher ? Theme.c.on_primary : Theme.c.tertiary
    }
}
