// What is playing.
//
// Click plays or pauses, scroll steps tracks. The label is capped like the
// window title so a long album name cannot own the bar.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    visible: Players.has

    onClicked: Players.playPause()
    onScrolled: delta => delta > 0 ? Players.next() : Players.previous()

    Glyph {
        text: Players.playing ? Icons.pause : Icons.play
        color: Players.playing ? Look.c.primary : Look.c.on_surface_dim
    }

    StyledText {
        id: label

        visible: !Look.vertical
        text: Players.label()
        width: Math.min(label.implicitWidth, Math.round(root.Screen.width / 5))
    }
}
