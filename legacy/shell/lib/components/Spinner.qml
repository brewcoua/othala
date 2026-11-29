// Something is in progress: the refresh glyph, turning while `running`.

import QtQuick
import qs.lib.services

Glyph {
    id: root

    property bool running: true

    text: Icons.refresh
    color: Theme.c.primary

    RotationAnimation on rotation {
        running: root.running && root.visible
        from: 0
        to: 360
        duration: 1000
        loops: Animation.Infinite
        onStopped: root.rotation = 0
    }
}
