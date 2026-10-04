// What is playing, in full: which player, the cover turning inside a ring
// of the spectrum (Cava), the track, a seek bar, the controls, and the
// lyrics (Lyrics) following along.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell.Services.Mpris
import Quickshell.Widgets
import qs.services
import qs.components

RowLayout {
    id: root

    readonly property var player: Players.active

    spacing: Theme.spacing.normal

    function clock(seconds: real): string {
        const s = Math.max(0, Math.floor(seconds));
        return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
    }

    Card {
        Layout.fillHeight: true
        implicitWidth: Math.round(Theme.fontSize * 26)
        implicitHeight: main.implicitHeight + 2 * Theme.padding.large

        ColumnLayout {
            id: main

            anchors.fill: parent
            anchors.margins: Theme.padding.large
            spacing: Theme.spacing.normal

            // Which player, when there is more than one.
            Flow {
                Layout.fillWidth: true
                visible: Players.players.values.length > 1
                spacing: Theme.spacing.small

                Repeater {
                    model: Players.players.values

                    Chip {
                        required property var modelData

                        text: modelData.identity
                        glyph: modelData.isPlaying ? Icons.play : Icons.speaker
                        selected: modelData === root.player
                        onClicked: Players.choose(modelData)
                    }
                }
            }

            // The cover, turning while it plays, in a ring of bars.
            Item {
                id: disc

                readonly property real cover: Math.round(Theme.fontSize * 13)
                readonly property real reach: Math.round(Theme.fontSize * 2.6)

                Layout.alignment: Qt.AlignHCenter
                implicitWidth: disc.cover + 2 * disc.reach
                implicitHeight: implicitWidth

                // Mirrored left and right, lows at the bottom.
                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        strokeColor: Theme.c.primary
                        strokeWidth: Math.max(2, Math.round(Theme.fontSize * 0.25))
                        capStyle: ShapePath.RoundCap
                        fillColor: "transparent"

                        PathMultiline {
                            paths: {
                                const v = Cava.values;
                                const n = v.length;
                                const c = disc.width / 2;
                                const r = disc.cover / 2 + Theme.padding.normal;
                                const out = [];
                                for (let i = 0; i < n; i++) {
                                    const length = Math.max(1, v[i] * (disc.reach - Theme.padding.normal - 4));
                                    for (const side of [1, -1]) {
                                        const a = Math.PI / 2 + side * (i + 0.5) / n * Math.PI;
                                        out.push([Qt.point(c + r * Math.cos(a), c + r * Math.sin(a)), Qt.point(c + (r + length) * Math.cos(a), c + (r + length) * Math.sin(a))]);
                                    }
                                }
                                return out;
                            }
                        }
                    }
                }

                ClippingRectangle {
                    anchors.centerIn: parent
                    width: disc.cover
                    height: disc.cover
                    radius: width / 2
                    color: Theme.layer(3)

                    RotationAnimation on rotation {
                        from: 0
                        to: 360
                        duration: 30000
                        loops: Animation.Infinite
                        running: true
                        paused: !Players.playing
                    }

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
                        font.pixelSize: Theme.iconSize * 3
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spacing.small / 2

                StyledText {
                    Layout.fillWidth: true
                    text: Players.has ? (Players.title || root.player.identity) : "Nothing playing"
                    font.pixelSize: Theme.fontSizes.larger
                    font.bold: true
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                    color: Theme.c.primary
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: Players.artist !== ""
                    text: Players.artist
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: Players.album !== ""
                    text: Players.album
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                visible: Players.length > 0
                spacing: 0

                Slider {
                    Layout.fillWidth: true
                    enabled: root.player?.canSeek ?? false
                    value: Players.position / Math.max(1, Players.length)
                    onMoved: v => Players.seek(v * Players.length)
                }

                RowLayout {
                    StyledText {
                        Layout.fillWidth: true
                        text: root.clock(Players.position)
                        font.pixelSize: Theme.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }

                    StyledText {
                        text: root.clock(Players.length)
                        font.pixelSize: Theme.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: Theme.spacing.small
                enabled: Players.has

                IconButton {
                    visible: root.player?.shuffleSupported ?? false
                    icon: Icons.shuffle
                    filled: root.player?.shuffle ?? false
                    onClicked: root.player.shuffle = !root.player.shuffle
                }

                IconButton {
                    icon: Icons.previous
                    onClicked: Players.previous()
                }

                IconButton {
                    icon: Players.playing ? Icons.pause : Icons.play
                    filled: true
                    size: Theme.iconSize + 2 * Theme.padding.large
                    onClicked: Players.playPause()
                }

                IconButton {
                    icon: Icons.next
                    onClicked: Players.next()
                }

                // None, then the playlist, then the track.
                IconButton {
                    visible: root.player?.loopSupported ?? false
                    icon: root.player?.loopState === MprisLoopState.Track ? Icons.repeatOne : Icons.repeat
                    filled: (root.player?.loopState ?? MprisLoopState.None) !== MprisLoopState.None
                    onClicked: {
                        const state = root.player.loopState;
                        root.player.loopState = state === MprisLoopState.None ? MprisLoopState.Playlist : (state === MprisLoopState.Playlist ? MprisLoopState.Track : MprisLoopState.None);
                    }
                }
            }
        }
    }

    // The lyrics, the current line held in the middle.
    Card {
        Layout.fillHeight: true
        implicitWidth: Math.round(Theme.fontSize * 24)

        ListView {
            id: lyrics

            anchors.fill: parent
            anchors.margins: Theme.padding.large
            clip: true
            spacing: Theme.spacing.small
            model: Lyrics.lines
            currentIndex: Lyrics.current
            highlightRangeMode: ListView.ApplyRange
            preferredHighlightBegin: height / 2 - Theme.fontSize
            preferredHighlightEnd: height / 2 + Theme.fontSize
            highlightMoveDuration: Theme.anim.durations.normal

            delegate: StyledText {
                required property var modelData
                required property int index

                readonly property bool current: index === Lyrics.current

                width: lyrics.width
                text: modelData.text || "♪"
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                font.bold: current
                font.pixelSize: current ? Theme.fontSizes.larger : Theme.fontSizes.normal
                color: current ? Theme.c.primary : Theme.c.on_surface_dim
                opacity: !Lyrics.synced || current ? 1 : 0.7

                Behavior on font.pixelSize {
                    Anim {}
                }
            }
        }

        ColumnLayout {
            anchors.centerIn: parent
            visible: Lyrics.lines.length === 0
            spacing: Theme.spacing.small

            Glyph {
                Layout.alignment: Qt.AlignHCenter
                text: Icons.lyrics
                font.pixelSize: Theme.iconSize * 2
                color: Theme.c.on_surface_dim
            }

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Lyrics.loading ? "Looking for lyrics" : "No lyrics"
                color: Theme.c.on_surface_dim
            }
        }
    }
}
