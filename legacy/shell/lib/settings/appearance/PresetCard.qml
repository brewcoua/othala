// A preset as a card: its wallpaper, name, scheme and palette. A click
// applies it; a user preset also offers its removal.

import QtQuick
import QtQuick.Layouts
import Quickshell.Widgets
import qs.lib.components
import qs.lib.services
import qs.services

Rectangle {
    id: root

    required property var preset

    property bool active: false
    property bool removable: false

    signal clicked
    signal removed

    readonly property var wallpaper: root.preset.wallpaper
    readonly property string image: root.wallpaper ? (root.wallpaper.thumb || root.wallpaper.path || "") : ""

    implicitHeight: column.implicitHeight + 2 * Style.padding.normal
    radius: Style.rounding.normal
    color: Theme.layer(1)
    border.width: root.active ? 2 : Theme.border
    border.color: root.active ? Theme.c.primary : Theme.c.border

    StateLayer {
        onClicked: root.clicked()
    }

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Style.padding.normal
        spacing: Style.spacing.small

        ClippingRectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: width * 9 / 16
            radius: Style.rounding.small
            color: root.preset.colors.surface

            Image {
                anchors.fill: parent
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                source: root.image !== "" ? "file://" + root.image : ""
                sourceSize.width: parent.width
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Style.spacing.small

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    text: root.preset.shipped ? root.preset.name : root.preset.preset
                    font.bold: root.active
                }

                StyledText {
                    Layout.fillWidth: true
                    text: root.preset.scheme + (root.preset.match_wallpaper ? " · matches wallpaper" : "")
                    font.pixelSize: Style.fontSizes.small
                    color: Theme.c.on_surface_dim
                }
            }

            Glyph {
                visible: root.active
                text: Icons.check
                color: Theme.c.primary
            }

            IconButton {
                visible: root.removable
                icon: Icons.forget
                onClicked: root.removed()
            }
        }

        Swatches {
            colors: root.preset.colors
        }
    }
}
