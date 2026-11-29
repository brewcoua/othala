// A small player: which application is playing, with a button to step to
// the next one, the cover with the track's progress arched over it, the
// track beside it, and the controls under both. The seek bar, lyrics and
// player list stay in the dashboard.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell
import Quickshell.Services.Mpris
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

ColumnLayout {
    id: player

    readonly property var mpris: Players.active
    readonly property string sourceIcon: {
        const entry = player.mpris ? DesktopEntries.heuristicLookup(player.mpris.desktopEntry || player.mpris.identity) : null;
        return entry ? Quickshell.iconPath(entry.icon, true) : "";
    }
    readonly property real progress: Players.length > 0 ? Players.position / Players.length : 0
    property real shownProgress: player.progress
    // Every control in the row stands this tall; play is the wide one.
    // Measured from the font, not iconSize, so the row fits the popout at
    // either density.
    readonly property real control: Math.round(Theme.fontSize * 3.2)

    Behavior on shownProgress {
        Anim {
            duration: Style.anim.durations.large
        }
    }

    spacing: Style.spacing.normal

    // Position is not signalled; poll it while the popout is open.
    Timer {
        interval: 500
        running: Players.playing
        repeat: true
        triggeredOnStart: true
        onTriggered: Players.tick()
    }

    RowLayout {
        spacing: Style.spacing.small

        Item {
            implicitWidth: Style.iconSize
            implicitHeight: Style.iconSize

            IconImage {
                anchors.centerIn: parent
                implicitSize: Style.ink(Style.iconSizes.normal)
                visible: player.sourceIcon !== ""
                source: player.sourceIcon
                asynchronous: true
            }

            Glyph {
                anchors.centerIn: parent
                visible: player.sourceIcon === ""
                text: Icons.music
                color: Theme.c.on_surface_dim
            }
        }

        StyledText {
            Layout.fillWidth: true
            text: player.mpris?.identity ?? ""
            color: Theme.c.on_surface_dim
            elide: Text.ElideRight
        }

        IconButton {
            visible: Players.list.length > 1
            icon: Icons.swap
            onClicked: Players.choose(Players.list[(Players.list.indexOf(player.mpris) + 1) % Players.list.length])
        }
    }

    RowLayout {
        spacing: Style.spacing.normal

        Item {
            id: disc

            readonly property real thickness: Math.round(Theme.fontSize * 0.45)
            readonly property real gap: Style.spacing.small

            Layout.alignment: Qt.AlignVCenter
            Layout.preferredWidth: Math.round(Theme.fontSize * 9)
            Layout.preferredHeight: width

            Shape {
                anchors.fill: parent
                preferredRendererType: Shape.CurveRenderer

                ShapePath {
                    strokeColor: Theme.layer(3)
                    strokeWidth: disc.thickness
                    fillColor: "transparent"
                    capStyle: ShapePath.RoundCap

                    PathAngleArc {
                        centerX: disc.width / 2
                        centerY: disc.height / 2
                        radiusX: (disc.width - disc.thickness) / 2
                        radiusY: radiusX
                        startAngle: -180
                        sweepAngle: 180
                    }
                }

                ShapePath {
                    strokeColor: Theme.c.primary
                    strokeWidth: disc.thickness
                    fillColor: "transparent"
                    capStyle: ShapePath.RoundCap

                    PathAngleArc {
                        centerX: disc.width / 2
                        centerY: disc.height / 2
                        radiusX: (disc.width - disc.thickness) / 2
                        radiusY: radiusX
                        startAngle: -180
                        sweepAngle: 180 * player.shownProgress
                    }
                }
            }

            ClippingRectangle {
                anchors.fill: parent
                anchors.margins: disc.thickness + disc.gap
                radius: width / 2
                color: Theme.layer(3)

                Image {
                    anchors.fill: parent
                    source: Players.art
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    visible: Players.art !== ""
                }

                Glyph {
                    anchors.centerIn: parent
                    visible: Players.art === ""
                    text: Icons.music
                    font.pixelSize: Style.iconSizes.large
                    color: Theme.c.on_surface_dim
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            spacing: Style.spacing.small / 2

            StyledText {
                Layout.fillWidth: true
                text: Players.title || "Unknown title"
                font.pixelSize: Style.fontSizes.larger
                font.bold: true
                color: Theme.c.primary
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
            }

            StyledText {
                Layout.fillWidth: true
                text: Players.artist || "Unknown artist"
                color: Theme.c.secondary
                elide: Text.ElideRight
            }

            StyledText {
                Layout.fillWidth: true
                text: Players.album || "Unknown album"
                font.pixelSize: Style.fontSizes.small
                color: Theme.c.on_surface_dim
                elide: Text.ElideRight
            }
        }
    }

    RowLayout {
        Layout.alignment: Qt.AlignHCenter
        spacing: Style.spacing.small

        IconButton {
            visible: player.mpris?.shuffleSupported ?? false
            size: player.control
            icon: Icons.shuffle
            filled: player.mpris?.shuffle ?? false
            onClicked: player.mpris.shuffle = !player.mpris.shuffle
        }

        IconButton {
            size: player.control
            fill: 1
            icon: Icons.previous
            onClicked: Players.previous()
        }

        // Round while paused, squarer while playing, as the dashboard's.
        Rectangle {
            implicitWidth: Math.round(player.control * 1.6)
            implicitHeight: player.control
            radius: Players.playing ? Style.rounding.normal : height / 2
            color: Players.playing ? Theme.c.primary : Theme.fade(Theme.c.primary, 0.2)

            Behavior on radius {
                Anim {}
            }

            Behavior on color {
                CAnim {}
            }

            Glyph {
                anchors.centerIn: parent
                text: Players.playing ? Icons.pause : Icons.play
                fill: 1
                color: Players.playing ? Theme.c.on_primary : Theme.c.primary
                font.pixelSize: Style.iconSizes.larger
            }

            StateLayer {
                colour: Players.playing ? Theme.c.on_primary : Theme.c.primary
                onClicked: Players.playPause()
            }
        }

        IconButton {
            size: player.control
            fill: 1
            icon: Icons.next
            onClicked: Players.next()
        }

        // None, then the playlist, then the track.
        IconButton {
            visible: player.mpris?.loopSupported ?? false
            size: player.control
            icon: player.mpris?.loopState === MprisLoopState.Track ? Icons.repeatOne : Icons.repeat
            filled: (player.mpris?.loopState ?? MprisLoopState.None) !== MprisLoopState.None
            onClicked: {
                const state = player.mpris.loopState;
                player.mpris.loopState = state === MprisLoopState.None ? MprisLoopState.Playlist : (state === MprisLoopState.Playlist ? MprisLoopState.Track : MprisLoopState.None);
            }
        }
    }
}
