// The active theme, and the way into the switcher.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    highlight: Ui.switcher

    onClicked: Ui.toggle("switcher")

    Glyph {
        text: Icons.palette
        color: Ui.switcher ? Theme.c.on_primary : Theme.c.on_surface_dim
    }

    StyledText {
        visible: !Theme.vertical
        text: Theme.themeName
        color: Ui.switcher ? Theme.c.on_primary : Theme.c.on_surface
    }
}
