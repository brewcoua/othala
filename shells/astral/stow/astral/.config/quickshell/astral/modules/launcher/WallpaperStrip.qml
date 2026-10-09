// `>wallpaper`: the same rows, as a strip of pictures with the selected
// one centred; Up opens them as a grid.

import QtQuick
import qs.lib.services
import qs.services
import qs.components

ListView {
    id: wallpapers

    required property var launcher

    readonly property int cardWidth: Math.round(width / 3)

    visible: launcher.carousel && !launcher.grid
    height: Math.round(wallpapers.cardWidth * 9 / 16 * 1.15)
    orientation: ListView.Horizontal
    clip: true
    // Room for the selected card's scale.
    spacing: Math.round(wallpapers.cardWidth * 0.12)
    currentIndex: launcher.selected
    highlightMoveDuration: Style.anim.durations.normal
    highlightRangeMode: ListView.StrictlyEnforceRange
    preferredHighlightBegin: (wallpapers.width - wallpapers.cardWidth) / 2
    preferredHighlightEnd: (wallpapers.width + wallpapers.cardWidth) / 2
    model: launcher.carousel && !launcher.grid ? launcher.results : []

    delegate: WallpaperCard {
        launcher: wallpapers.launcher
        anchors.verticalCenter: parent?.verticalCenter
        width: wallpapers.cardWidth
    }

    EmptyState {
        launcher: wallpapers.launcher
    }
}
