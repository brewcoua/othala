// What is playing, as a note beside the tray.
//
// Hover shows a small player beside the bar, click plays or pauses, scroll
// steps tracks. The full player stays in the dashboard.

import QtQuick
import qs.services
import qs.components

BarPill {
    id: root

    visible: Players.has
    popout: "media"

    onClicked: Players.playPause()
    onScrolled: delta => delta > 0 ? Players.next() : Players.previous()

    Glyph {
        text: Icons.music
        color: Players.playing ? Theme.c.primary : Theme.c.on_surface_dim
    }
}
