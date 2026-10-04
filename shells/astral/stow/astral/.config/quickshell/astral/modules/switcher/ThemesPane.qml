// The Themes tab: every theme the CLI could resolve, and every one it could not.
//
// Broken themes are listed rather than dropped. A theme whose wallpaper is not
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
        anchors.bottomMargin: broken.visible ? Theme.padding.normal : 0

        clip: true
        model: Themes.themes
        cacheBuffer: grid.cellHeight * 2

        readonly property int columns: Math.max(1, Math.floor(grid.width / Math.round(Theme.fontSize * 22)))

        cellWidth: Math.floor(grid.width / grid.columns)
        cellHeight: Math.round(grid.cellWidth * 9 / 16) + Math.round(Theme.fontSize * 3.4) + 3 * Theme.padding.normal

        delegate: ThemeCard {
            id: card

            required property var modelData

            entry: card.modelData
            width: grid.cellWidth - Theme.gap
            height: grid.cellHeight - Theme.gap
        }
    }

    StyledText {
        anchors.centerIn: grid
        width: grid.width - 2 * Theme.padding.normal
        visible: Themes.themes.length === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Theme.c.on_surface_dim
        text: Themes.ready ? "No theme resolves on this machine." : "Building the catalogue — run `othala theme index` if this stays empty."
    }

    Column {
        id: broken

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        spacing: Theme.padding.small
        visible: Themes.broken.length > 0

        Repeater {
            model: Themes.broken

            delegate: Row {
                id: row

                required property var modelData

                width: broken.width
                spacing: Theme.padding.normal

                Glyph {
                    id: sign

                    text: Icons.warning
                    color: Theme.c.warning
                }

                StyledText {
                    width: row.width - row.spacing - sign.width
                    text: row.modelData.theme + ": " + row.modelData.error
                    color: Theme.c.on_surface_dim
                }
            }
        }
    }
}
