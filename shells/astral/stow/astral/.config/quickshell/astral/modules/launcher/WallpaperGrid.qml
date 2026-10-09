// `>wallpaper`, all at once: `columns` across, scrolling by rows, the
// closest fits to the scheme first. Down past the last row goes back to
// the strip.

import QtQuick
import qs.lib.services
import qs.services
import qs.components

GridView {
    id: gallery

    required property var launcher

    readonly property int columns: 5
    readonly property int gap: Style.spacing.normal

    visible: launcher.carousel && launcher.grid
    cellWidth: Math.floor(gallery.width / gallery.columns)
    cellHeight: Math.round((gallery.cellWidth - gallery.gap) * 9 / 16) + gallery.gap
    height: gallery.cellHeight * 4
    clip: true
    currentIndex: launcher.selected
    highlightMoveDuration: Style.anim.durations.normal
    highlightRangeMode: GridView.ApplyRange
    preferredHighlightBegin: 0
    preferredHighlightEnd: gallery.height
    model: launcher.carousel && launcher.grid ? launcher.results : []

    delegate: Item {
        id: cell

        required property int index
        required property var modelData

        width: gallery.cellWidth
        height: gallery.cellHeight

        WallpaperCard {
            launcher: gallery.launcher
            anchors.centerIn: parent
            width: gallery.cellWidth - gallery.gap
            index: cell.index
            modelData: cell.modelData
            lift: 1.06
        }
    }

    EmptyState {
        launcher: gallery.launcher
    }
}
