// The active look, and the way into the switcher.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    highlight: Ui.switcher

    onClicked: Ui.toggle("switcher")

    Glyph {
        text: Icons.palette
        color: Ui.switcher ? Look.c.on_primary : Look.c.on_surface_dim
    }

    StyledText {
        visible: !Look.vertical
        text: Look.lookName
        color: Ui.switcher ? Look.c.on_primary : Look.c.on_surface
    }
}
