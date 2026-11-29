// An icon button in a ToolBar, named in a tooltip.

import QtQuick
import qs.lib.components

IconButton {
    id: root

    property string tip: ""

    // Round, to sit concentric in the pill around it.
    radius: root.height / 2

    HoverHandler {
        id: hover
    }

    Tooltip {
        text: root.tip
        visible: hover.hovered
    }
}
