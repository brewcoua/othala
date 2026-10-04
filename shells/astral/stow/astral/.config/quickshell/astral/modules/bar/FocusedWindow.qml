// The focused window's title, capped at a quarter of the screen so a long
// title cannot push the rest of the bar off the edge.

import QtQuick
import qs.services
import qs.components

StyledText {
    id: root

    visible: !Theme.vertical && root.text.length > 0
    text: Hypr.activeTitle
    color: Theme.c.on_surface_dim

    width: Math.min(root.implicitWidth, Math.round(root.Screen.width / 4))
}
