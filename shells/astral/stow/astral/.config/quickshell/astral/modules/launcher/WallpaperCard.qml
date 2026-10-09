// One wallpaper row as a picture, for the strip and the grid.

import QtQuick
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

ClippingRectangle {
    id: card

    required property var launcher
    required property int index
    required property var modelData

    readonly property bool selected: launcher.selected === card.index
    // The selected card's scale; the grid's neighbours sit closer.
    property real lift: 1.12

    height: Math.round(card.width * 9 / 16)
    scale: card.selected ? card.lift : 0.92
    radius: Style.rounding.normal
    color: Theme.layer(2)
    border.width: card.modelData.current ? Math.max(2, Theme.border) : 0
    border.color: Theme.c.primary

    Behavior on scale {
        Anim {}
    }

    Image {
        anchors.fill: parent
        anchors.margins: card.border.width
        visible: card.modelData.image !== undefined
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        source: card.modelData.image ? "file://" + card.modelData.image : ""
        sourceSize.width: card.width
    }

    Glyph {
        anchors.centerIn: parent
        visible: card.modelData.icon !== undefined
        text: launcher.glyph(card.modelData.icon)
        font.pixelSize: Style.iconSizes.large
        color: Theme.c.on_surface_dim
    }

    // Among the closest to the scheme (Commands.qml).
    Rectangle {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: Style.padding.small
        visible: card.modelData.fits === true
        width: badge.implicitWidth + Style.padding.small * 2
        height: width
        radius: width / 2
        color: Theme.fade(Theme.c.base, 0.75)

        Glyph {
            id: badge

            anchors.centerIn: parent
            text: Icons.palette
            color: Theme.c.primary
            font.pixelSize: Style.iconSize
        }
    }

    // The name is only legible over an arbitrary photograph if it
    // carries its own ground.
    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: label.implicitHeight + Style.padding.small
        visible: card.selected
        color: Theme.fade(Theme.c.base, 0.75)

        StyledText {
            id: label

            anchors.left: parent.left
            anchors.right: dots.left
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: Style.padding.normal
            anchors.rightMargin: Style.spacing.small
            text: card.modelData.title
            elide: Text.ElideRight
            font.pixelSize: Style.fontSizes.small
        }

        Row {
            id: dots

            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.rightMargin: Style.padding.normal
            spacing: Style.padding.small

            Repeater {
                model: card.modelData.palette ?? []

                delegate: Rectangle {
                    required property string modelData

                    width: Math.round(Theme.fontSize * 0.8)
                    height: width
                    radius: width / 2
                    color: modelData
                    border.width: 1
                    border.color: Theme.fade(Theme.c.on_surface, 0.3)
                }
            }
        }
    }

    StateLayer {
        onEntered: launcher.selected = card.index
        onClicked: {
            launcher.selected = card.index;
            launcher.launch();
        }
    }
}
