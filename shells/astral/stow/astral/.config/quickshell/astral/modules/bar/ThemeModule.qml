// The active theme, and the way into the switcher: the launcher's `>theme`.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    onClicked: Ui.prompt(">theme ")

    Glyph {
        text: Icons.palette
        color: Theme.c.on_surface_dim
    }
}
