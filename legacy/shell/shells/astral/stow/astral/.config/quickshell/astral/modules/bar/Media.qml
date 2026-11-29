// What is playing, as a note beside the tray.
//
// A click opens a small player beside the bar, a middle click plays or
// pauses, scroll steps tracks. The full player stays in the dashboard.

import QtQuick
import qs.lib.services
import qs.components
import qs.lib.components

BarPill {
    id: root

    visible: Players.has
    popout: "media"

    onMiddleClicked: Players.playPause()
    onScrolled: delta => delta > 0 ? Players.next() : Players.previous()

    Glyph {
        text: Icons.music
        color: root.highlight ? Theme.c.on_primary : Players.playing ? Theme.c.primary : Theme.c.on_surface_dim
    }
}
