// One player: its application's icon, whether it plays, and buttons to
// bring up its window or quit it. Choosing it makes it the one shown.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Services.Mpris
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

Rectangle {
    id: row

    required property var modelData

    readonly property string icon: {
        const entry = DesktopEntries.heuristicLookup(row.modelData.desktopEntry || row.modelData.identity);
        return entry ? Quickshell.iconPath(entry.icon, true) : "";
    }
    // The player's window. Players advertise Raise but may ignore it
    // (Spotify does on Wayland), so Hyprland focuses the window instead.
    readonly property var window: {
        const id = (row.modelData.desktopEntry || row.modelData.identity).toLowerCase();
        return Hypr.toplevels.values.find(t => Hypr.appId(t).toLowerCase() === id) ?? null;
    }
    readonly property string status: row.modelData.isPlaying ? "Playing" : (row.modelData.playbackState === MprisPlaybackState.Paused ? "Paused" : "Stopped")

    Layout.fillWidth: true
    implicitHeight: line.implicitHeight + 2 * Style.padding.small
    radius: Style.rounding.normal
    color: row.modelData === Players.active ? Theme.layer(3) : "transparent"

    Behavior on color {
        CAnim {}
    }

    // Under the buttons, so they keep their own clicks.
    StateLayer {
        onClicked: Players.choose(row.modelData)
    }

    RowLayout {
        id: line

        anchors.fill: parent
        anchors.margins: Style.padding.small
        anchors.leftMargin: Style.padding.normal
        spacing: Style.spacing.small

        Item {
            implicitWidth: Style.iconSizes.larger
            implicitHeight: implicitWidth

            IconImage {
                anchors.fill: parent
                visible: row.icon !== ""
                source: row.icon
                asynchronous: true
            }

            Glyph {
                anchors.centerIn: parent
                visible: row.icon === ""
                text: Icons.music
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0

            StyledText {
                Layout.fillWidth: true
                text: row.modelData.identity
                font.bold: true
                elide: Text.ElideRight
            }

            StyledText {
                Layout.fillWidth: true
                text: row.status
                font.pixelSize: Style.fontSizes.small
                color: row.modelData.isPlaying ? Theme.c.primary : Theme.c.on_surface_dim
                elide: Text.ElideRight
            }
        }

        IconButton {
            icon: Icons.raise
            enabled: row.window !== null || row.modelData.canRaise
            onClicked: {
                if (row.window)
                    Hypr.focusWindow(row.window.address);
                else
                    row.modelData.raise();
                Ui.closeAll();
            }
        }

        IconButton {
            icon: Icons.close
            enabled: row.modelData.canQuit
            onClicked: row.modelData.quit()
        }
    }
}
