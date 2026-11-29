// What is playing: the cover with the track's progress arched over it,
// the track, the controls, and a cat drumming at the music's tempo.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

Card {
    id: player

    readonly property real progress: Players.length > 0 ? Players.position / Players.length : 0
    property real shownProgress: player.progress

    Behavior on shownProgress {
        Anim {
            duration: Style.anim.durations.large
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Style.padding.large
        spacing: Style.spacing.small

        Item {
            id: disc

            readonly property real thickness: Math.round(Theme.fontSize * 0.45)
            readonly property real gap: Style.spacing.small

            Layout.fillWidth: true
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
                color: Theme.layer(2)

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

        StyledText {
            Layout.fillWidth: true
            text: Players.has ? (Players.title || "Unknown title") : "Nothing playing"
            font.bold: true
            color: Theme.c.primary
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
        }

        StyledText {
            Layout.fillWidth: true
            visible: Players.has
            text: Players.album || "Unknown album"
            font.pixelSize: Style.fontSizes.small
            color: Theme.c.on_surface_dim
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
        }

        StyledText {
            Layout.fillWidth: true
            visible: Players.has
            text: Players.artist || "Unknown artist"
            color: Theme.c.secondary
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
        }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: Style.spacing.small
            enabled: Players.has

            IconButton {
                icon: Icons.previous
                onClicked: Players.previous()
            }

            IconButton {
                icon: Players.playing ? Icons.pause : Icons.play
                filled: true
                onClicked: Players.playPause()
            }

            IconButton {
                icon: Icons.next
                onClicked: Players.next()
            }
        }

        // From caelestia's assets. Its native pace is a 300 BPM track.
        AnimatedImage {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: Math.round(Theme.fontSize * 3)
            source: Qt.resolvedUrl("../../assets/bongocat.gif")
            playing: Players.playing
            speed: Cava.bpm / 300
            fillMode: Image.PreserveAspectFit
            asynchronous: true
        }
    }
}
