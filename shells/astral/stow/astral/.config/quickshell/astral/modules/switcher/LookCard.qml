// One look, as the switcher shows it: its wallpaper, its palette, its name.
//
// Hovering assigns the catalogue entry to Look.preview, which repaints the
// entire shell in that look and touches nothing on disk. Clicking runs
// `othala look use`, which is what makes it true for Hyprland, the terminal,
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

    readonly property bool active: Look.data !== null && Look.data.look === root.entry.look
    readonly property bool hovered: pointer.containsMouse
    readonly property string image: root.entry.wallpaper ? (root.entry.wallpaper.thumb || root.entry.wallpaper.path || "") : ""

    radius: Look.innerRadius()
    color: Look.c.surface_alt

    border.width: root.active ? Math.max(2, Look.border) : Look.border
    border.color: root.active ? Look.c.primary : (root.hovered ? Look.c.border_active : Look.c.border)

    Behavior on border.color {
        ColorAnimation {
            duration: 120
        }
    }

    // The look's own surface, showing through wherever the wallpaper is not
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
        anchors.bottomMargin: Look.pad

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
        anchors.margins: Look.pad
        spacing: Math.round(Look.pad / 2)

        Row {
            width: parent.width
            spacing: Look.pad

            StyledText {
                width: parent.width - marker.width - Look.pad
                text: root.entry.name
                color: Look.c.on_surface
                font.pixelSize: Math.round(Look.fontSize * 1.1)
            }

            Glyph {
                id: marker

                anchors.verticalCenter: parent.verticalCenter
                visible: root.active
                text: Icons.check
                color: Look.c.primary
            }
        }

        StyledText {
            width: parent.width
            text: root.entry.match_wallpaper ? root.entry.scheme + " · matches wallpaper" : root.entry.scheme
            color: Look.c.on_surface_dim
            font.pixelSize: Math.round(Look.fontSize * 0.85)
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

        onEntered: Look.preview = root.entry
        onExited: {
            if (Look.preview === root.entry)
                Look.preview = null;
        }

        // The preview deliberately survives the click: the apply takes a
        // moment, and dropping back to the old look for the length of it is
        // a flicker the switcher exists to avoid. Moving the pointer away
        // clears it, by which time look.json has caught up.
        onClicked: Looks.use(root.entry.look)
    }
}
