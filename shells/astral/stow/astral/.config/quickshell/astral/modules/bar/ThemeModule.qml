// The way into the Settings app's Appearance page.

import QtQuick
import qs.lib.services
import qs.components
import qs.lib.components

BarPill {
    id: root

    onClicked: {
        Ui.closeAll();
        Ui.openSettings("appearance");
    }

    Glyph {
        text: Icons.palette
        color: Theme.c.on_surface_dim
    }
}
