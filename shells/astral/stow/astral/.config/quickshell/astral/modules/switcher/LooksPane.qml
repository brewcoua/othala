// The Looks tab: every look the CLI could resolve, and every one it could not.
//
// Broken looks are listed rather than dropped. A look whose wallpaper is not
// on this machine disappearing silently is the switcher lying about what the
// repository holds; the reason the CLI gave is the fix.

import QtQuick
import qs.services
import qs.components

Item {
    id: root

    GridView {
        id: grid

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: broken.visible ? broken.top : parent.bottom
        anchors.bottomMargin: broken.visible ? Look.padding.normal : 0

        clip: true
        model: Looks.looks
        cacheBuffer: grid.cellHeight * 2

        readonly property int columns: Math.max(1, Math.floor(grid.width / Math.round(Look.fontSize * 22)))

        cellWidth: Math.floor(grid.width / grid.columns)
        cellHeight: Math.round(grid.cellWidth * 9 / 16) + Math.round(Look.fontSize * 3.4) + 3 * Look.padding.normal

        delegate: LookCard {
            id: card

            required property var modelData

            entry: card.modelData
            width: grid.cellWidth - Look.gap
            height: grid.cellHeight - Look.gap
        }
    }

    StyledText {
        anchors.centerIn: grid
        width: grid.width - 2 * Look.padding.normal
        visible: Looks.looks.length === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Look.c.on_surface_dim
        text: Looks.ready ? "No look resolves on this machine." : "Building the catalogue — run `othala look index` if this stays empty."
    }

    Column {
        id: broken

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        spacing: Look.padding.small
        visible: Looks.broken.length > 0

        Repeater {
            model: Looks.broken

            delegate: Row {
                id: row

                required property var modelData

                width: broken.width
                spacing: Look.padding.normal

                Glyph {
                    id: sign

                    text: Icons.warning
                    color: Look.c.warning
                }

                StyledText {
                    width: row.width - row.spacing - sign.width
                    text: row.modelData.look + ": " + row.modelData.error
                    color: Look.c.on_surface_dim
                }
            }
        }
    }
}
