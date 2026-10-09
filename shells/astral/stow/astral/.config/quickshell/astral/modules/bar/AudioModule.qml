// Output volume.
//
// Click mutes, right-click mutes the microphone, scroll changes the volume in
// the same 5% steps the media keys use (conf.d/40-binds.lua), so the bar and
// the keyboard never disagree about where the volume is.

import QtQuick
import qs.lib.services
import qs.components
import qs.lib.components

BarPill {
    id: root

    visible: Audio.ready

    onClicked: Audio.toggleMute()
    onRightClicked: Audio.toggleSourceMute()
    onScrolled: delta => Audio.addVolume(delta * 0.05)

    Glyph {
        text: Icons.volume(Audio.volume, Audio.muted)
        color: Audio.muted ? Theme.c.on_surface_dim : Theme.c.on_surface
    }

    Glyph {
        visible: Audio.sourceMuted
        text: Icons.micOff
        color: Theme.c.on_surface_dim
    }
}
