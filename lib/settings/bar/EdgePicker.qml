// Four small screens, each with the bar drawn on one edge; the one for
// `edge` is selected.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

RowLayout {
    id: root

    property string edge: "left"

    signal picked(string edge)

    spacing: Style.spacing.normal

    Repeater {
        model: ["top", "bottom", "left", "right"]

        delegate: Rectangle {
            id: tile

            required property string modelData

            readonly property bool selected: root.edge === tile.modelData
            readonly property bool vertical: tile.modelData === "left" || tile.modelData === "right"

            implicitWidth: Style.iconSize * 3.5
            implicitHeight: Style.iconSize * 2.5
            radius: Style.rounding.small
            color: Theme.layer(1)
            border.width: tile.selected ? 2 : Theme.border
            border.color: tile.selected ? Theme.c.primary : Theme.c.border

            Rectangle {
                width: tile.vertical ? 6 : tile.width - 8
                height: tile.vertical ? tile.height - 8 : 6
                x: tile.modelData === "right" ? tile.width - width - 4 : 4
                y: tile.modelData === "bottom" ? tile.height - height - 4 : 4
                radius: 3
                color: tile.selected ? Theme.c.primary : Theme.c.on_surface_dim
            }

            StyledText {
                anchors.centerIn: parent
                text: tile.modelData
                font.pixelSize: Style.fontSizes.small
                color: tile.selected ? Theme.c.primary : Theme.c.on_surface_dim
            }

            StateLayer {
                onClicked: root.picked(tile.modelData)
            }
        }
    }
}
