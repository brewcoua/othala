// One theme, as the switcher shows it: its wallpaper, its palette, its name.
//
// Hovering assigns the catalogue entry to Theme.preview, which repaints the
// entire shell in that theme and touches nothing on disk. Clicking runs
// `othala theme use`, which is what makes it true for Hyprland, the terminal,
// Neovim and everything else outside this process.

import QtQuick
import Quickshell.Widgets
import qs.services
import qs.components

// ClippingRectangle, because clip ignores radius: a plain Rectangle lets the
// wallpaper's square corners stick out over its own rounded ones.
ClippingRectangle {
    id: root

    required property var entry

    readonly property bool active: Theme.data !== null && Theme.data.theme === root.entry.theme
    readonly property bool hovered: pointer.containsMouse
    readonly property string image: root.entry.wallpaper ? (root.entry.wallpaper.thumb || root.entry.wallpaper.path || "") : ""

    radius: Theme.rounding.normal
    color: root.hovered ? Theme.layer(3) : Theme.layer(2)

    border.width: root.active ? Math.max(2, Theme.border) : 0
    border.color: Theme.c.primary

    Behavior on border.color {
        ColorAnimation {
            duration: 120
        }
    }

    // The theme's own surface, showing through wherever the wallpaper is not
    // on this machine or has not decoded yet.
    Rectangle {
        anchors.fill: shot
        color: root.entry.colors.surface
    }

    Image {
        id: shot

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: footer.top
        anchors.bottomMargin: Theme.padding.normal

        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        smooth: true
        source: root.image === "" ? "" : "file://" + root.image
        sourceSize.width: Math.round(root.width)
    }

    Column {
        id: footer

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Theme.padding.normal
        spacing: Theme.padding.small

        Row {
            width: parent.width
            spacing: Theme.padding.normal

            StyledText {
                width: parent.width - marker.width - Theme.padding.normal
                text: root.entry.name
                color: Theme.c.on_surface
                font.pixelSize: Math.round(Theme.fontSize * 1.1)
            }

            Glyph {
                id: marker

                anchors.verticalCenter: parent.verticalCenter
                visible: root.active
                text: Icons.check
                color: Theme.c.primary
            }
        }

        StyledText {
            width: parent.width
            text: root.entry.match_wallpaper ? root.entry.scheme + " · matches wallpaper" : root.entry.scheme
            color: Theme.c.on_surface_dim
            font.pixelSize: Math.round(Theme.fontSize * 0.85)
        }

        Swatches {
            colors: root.entry.colors
        }
    }

    MouseArea {
        id: pointer

        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor

        onEntered: Theme.preview = root.entry
        onExited: {
            if (Theme.preview === root.entry)
                Theme.preview = null;
        }

        // The preview deliberately survives the click: the apply takes a
        // moment, and dropping back to the old theme for the length of it is
        // a flicker the switcher exists to avoid. Moving the pointer away
        // clears it, by which time theme.json has caught up.
        onClicked: Themes.use(root.entry.theme)
    }
}
