// The Wallpapers tab: every wallpaper installed on this machine.
//
// Only installed ones are listed, because the switcher provisions nothing
// (SPECS.md §4.5) — a card here always applies instantly. Picking one swaps
// the active look's wallpaper without changing which look is active, which is
// what `othala look wallpaper` means; the look's own wallpaper is one chip
// away again.

import QtQuick
import Quickshell.Widgets
import qs.services
import qs.components

Item {
    id: root

    readonly property var current: Look.data !== null ? Look.data.wallpaper : null

    Row {
        id: header

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Look.pad

        StyledText {
            anchors.verticalCenter: parent.verticalCenter
            text: Looks.wallpapers.length + " installed"
            color: Look.c.on_surface_dim
        }

        Chip {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.current !== null && root.current.override
            text: "Back to the look's own"
            glyph: Icons.undo
            onClicked: Looks.use(Look.data.look)
        }
    }

    GridView {
        id: grid

        anchors.top: header.bottom
        anchors.topMargin: Look.pad
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        clip: true
        model: Looks.wallpapers
        cacheBuffer: grid.cellHeight * 2

        readonly property int columns: Math.max(1, Math.floor(grid.width / Math.round(Look.fontSize * 16)))

        cellWidth: Math.floor(grid.width / grid.columns)
        cellHeight: Math.round(grid.cellWidth * 9 / 16) + Look.gap

        delegate: ClippingRectangle {
            id: tile

            required property var modelData

            readonly property bool active: root.current !== null && root.current.id === tile.modelData.id
            readonly property string image: tile.modelData.thumb || tile.modelData.path

            width: grid.cellWidth - Look.gap
            height: grid.cellHeight - Look.gap

            radius: Look.innerRadius()
            color: Look.c.surface_alt

            border.width: tile.active ? Math.max(2, Look.border) : Look.border
            border.color: tile.active ? Look.c.primary : (pointer.containsMouse ? Look.c.border_active : Look.c.border)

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
                height: label.implicitHeight + Look.pad
                visible: pointer.containsMouse || tile.active
                color: Look.fade(Look.c.base, 0.75)

                StyledText {
                    id: label

                    anchors.fill: parent
                    anchors.leftMargin: Look.pad
                    anchors.rightMargin: Look.pad
                    text: tile.modelData.id
                    color: Look.c.on_surface
                    font.pixelSize: Math.round(Look.fontSize * 0.85)
                }
            }

            MouseArea {
                id: pointer

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor

                onClicked: Looks.setWallpaper(tile.modelData.path)
            }
        }
    }

    StyledText {
        anchors.centerIn: grid
        width: grid.width - 2 * Look.pad
        visible: Looks.wallpapers.length === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Look.c.on_surface_dim
        text: "Nothing in ~/.local/share/othala/wallpapers is listed in assets/wallpapers.json."
    }
}
