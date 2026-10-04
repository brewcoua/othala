// The right edge's hover panel: volume, microphone and brightness as tall
// filled sliders, side by side. Clicking an icon mutes; scrolling over a
// slider steps it by 5%.

import QtQuick
import qs.services
import qs.components

Row {
    id: root

    padding: Theme.padding.normal
    spacing: Theme.spacing.small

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
