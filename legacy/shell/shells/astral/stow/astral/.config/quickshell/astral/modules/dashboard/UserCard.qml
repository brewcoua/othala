// Who, on what, for how long. The avatar is ~/.face, as display
// managers use it.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

Card {
    id: card

    implicitWidth: user.implicitWidth + 2 * Style.padding.large
    implicitHeight: user.implicitHeight + 2 * Style.padding.large

    function since(seconds: real): string {
        const days = Math.floor(seconds / 86400);
        const hours = Math.floor(seconds % 86400 / 3600);
        const minutes = Math.floor(seconds % 3600 / 60);
        return days > 0 ? days + " d " + hours + " h" : (hours > 0 ? hours + " h " + minutes + " min" : minutes + " min");
    }

    FileView {
        id: hostname

        path: "/etc/hostname"
    }

    // Read first so a missing ~/.face is not an Image error on every open.
    FileView {
        id: faceFile

        path: Quickshell.env("HOME") + "/.face"
        printErrors: false
    }

    RowLayout {
        id: user

        anchors.centerIn: parent
        spacing: Style.spacing.larger

        ClippingRectangle {
            implicitWidth: Math.round(Theme.fontSize * 5)
            implicitHeight: implicitWidth
            radius: width / 2
            color: Theme.layer(3)

            Image {
                id: face

                anchors.fill: parent
                source: faceFile.loaded ? "file://" + faceFile.path : ""
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
            }

            Glyph {
                anchors.centerIn: parent
                visible: face.status !== Image.Ready
                text: Icons.person
                fill: 1
                font.pixelSize: Style.iconSizes.large
                color: Theme.c.primary
            }
        }

        GridLayout {
            columns: 2
            rowSpacing: Style.spacing.small / 2
            columnSpacing: Style.spacing.small

            Mark {
                text: ""
                color: Theme.c.tertiary
            }

            StyledText {
                text: Quickshell.env("USER") + "@" + hostname.text().trim()
                font.bold: true
            }

            Glyph {
                text: Icons.desktop
                color: Theme.c.tertiary
            }

            StyledText {
                text: "Hyprland"
            }

            Glyph {
                text: Icons.clock
                color: Theme.c.tertiary
            }

            StyledText {
                text: "up " + card.since(SysStats.uptime)
            }
        }
    }
}
