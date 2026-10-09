// From caelestia's assets. Its native pace is a 300 BPM track.

import QtQuick
import qs.lib.services

AnimatedImage {
    height: Math.round(width * 126 / 200)
    source: Qt.resolvedUrl("../../assets/bongocat.gif")
    playing: Players.playing
    speed: Cava.bpm / 300
    fillMode: Image.PreserveAspectFit
    asynchronous: true
}
