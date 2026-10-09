// The right edge's hover panel (the left one when the bar is on the right): volume, microphone and brightness as tall
// filled sliders, side by side. Clicking an icon mutes; scrolling over a
// slider steps it by 5%.

import QtQuick
import qs.lib.services
import qs.services
import qs.lib.components

Row {
    id: root

    padding: Style.padding.normal
    spacing: Style.spacing.small

    Slider {
        vertical: true
        icon: Icons.volume(Audio.volume, Audio.muted)
        value: Audio.muted ? 0 : Audio.volume
        onMoved: v => Audio.setVolume(v)
        onIconClicked: Audio.toggleMute()
    }

    Slider {
        vertical: true
        visible: Audio.sourceReady
        icon: Audio.sourceMuted ? Icons.micOff : Icons.mic
        value: Audio.sourceMuted ? 0 : Audio.sourceVolume
        onMoved: v => Audio.setSourceVolume(v)
        onIconClicked: Audio.toggleSourceMute()
    }

    Slider {
        vertical: true
        visible: Brightness.available
        icon: Icons.brightness
        value: Brightness.percent / 100
        onMoved: v => Brightness.set(Math.round(v * 100))
    }
}
