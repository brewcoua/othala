// The Wallpapers tab: every wallpaper installed on this machine.
//
// Only installed ones are listed, because the switcher provisions nothing
// (SPECS.md §4.5) — a card here always applies instantly. Picking one swaps
// the active theme's wallpaper without changing which theme is active, which is
// what `othala theme wallpaper` means; the theme's own wallpaper is one chip
// away again.

import QtQuick
import Quickshell.Widgets
import qs.services
import qs.components

Item {
    id: root

    readonly property var current: Theme.data !== null ? Theme.data.wallpaper : null

    Row {
        id: header

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Theme.padding.normal

        StyledText {
            anchors.verticalCenter: parent.verticalCenter
            text: Themes.wallpapers.length + " installed"
            color: Theme.c.on_surface_dim
        }

        Chip {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.current !== null && root.current.override
            text: "Back to the theme's own"
            glyph: Icons.undo
            onClicked: Themes.use(Theme.data.theme)
        }
    }

    GridView {
        id: grid

        anchors.top: header.bottom
        anchors.topMargin: Theme.padding.normal
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        clip: true
        model: Themes.wallpapers
        cacheBuffer: grid.cellHeight * 2

        readonly property int columns: Math.max(1, Math.floor(grid.width / Math.round(Theme.fontSize * 16)))

        cellWidth: Math.floor(grid.width / grid.columns)
        cellHeight: Math.round(grid.cellWidth * 9 / 16) + Theme.gap

        delegate: ClippingRectangle {
            id: tile

            required property var modelData

            readonly property bool active: root.current !== null && root.current.id === tile.modelData.id
            readonly property string image: tile.modelData.thumb || tile.modelData.path

            width: grid.cellWidth - Theme.gap
            height: grid.cellHeight - Theme.gap

            radius: Theme.rounding.normal
            color: Theme.layer(2)

            border.width: tile.active ? Math.max(2, Theme.border) : 0
            border.color: Theme.c.primary

            Image {
                anchors.fill: parent
                anchors.margins: tile.border.width
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                smooth: true
                source: "file://" + tile.image
                sourceSize.width: Math.round(tile.width)
            }

            // The name is only legible over an arbitrary photograph if it
            // carries its own ground.
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: label.implicitHeight + Theme.padding.normal
                visible: pointer.containsMouse || tile.active
                color: Theme.fade(Theme.c.base, 0.75)

                StyledText {
                    id: label

                    anchors.fill: parent
                    anchors.leftMargin: Theme.padding.normal
                    anchors.rightMargin: Theme.padding.normal
                    text: tile.modelData.id
                    color: Theme.c.on_surface
                    font.pixelSize: Math.round(Theme.fontSize * 0.85)
                }
            }

            MouseArea {
                id: pointer

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor

                onClicked: Themes.setWallpaper(tile.modelData.path)
            }
        }
    }

    StyledText {
        anchors.centerIn: grid
        width: grid.width - 2 * Theme.padding.normal
        visible: Themes.wallpapers.length === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Theme.c.on_surface_dim
        text: "Nothing in ~/.local/share/othala/wallpapers is listed in assets/wallpapers.json."
    }
}
