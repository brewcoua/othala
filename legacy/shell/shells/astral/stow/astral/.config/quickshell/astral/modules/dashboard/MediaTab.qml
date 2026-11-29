// What is playing, in full: the cover turning inside a ring of the spectrum
// (Cava), the track, a seek bar and the controls; beside it every player,
// and the lyrics (Lyrics) following along, or bongocat when there are none.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell.Services.Mpris
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

RowLayout {
    id: root

    readonly property var player: Players.active
    // Every control in the row stands this tall; play is the wide one.
    readonly property real control: Math.round(Style.iconSize * 2.6)

    spacing: Style.spacing.normal

    function clock(seconds: real): string {
        const s = Math.max(0, Math.floor(seconds));
        return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
    }

    Card {
        Layout.fillHeight: true
        // Never narrower than the controls, which grow with the icons under
        // a roomier density.
        implicitWidth: Math.max(Math.round(Theme.fontSize * 26), controls.implicitWidth + 2 * Style.padding.large)
        implicitHeight: main.implicitHeight + 2 * Style.padding.large

        // In the corner beside the cover, out of the way of the lyrics.
        Bongocat {
            anchors.top: parent.top
            anchors.right: parent.right
            anchors.margins: Style.padding.normal
            visible: Lyrics.lines.length > 0
            width: Math.round(Theme.fontSize * 4)
        }

        ColumnLayout {
            id: main

            anchors.fill: parent
            anchors.margins: Style.padding.large
            spacing: Style.spacing.normal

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
                                const r = disc.cover / 2 + Style.padding.normal;
                                const out = [];
                                for (let i = 0; i < n; i++) {
                                    const length = Math.max(1, v[i] * (disc.reach - Style.padding.normal - 4));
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
                        font.pixelSize: Style.iconSizes.extraLarge
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Style.spacing.small / 2

                StyledText {
                    Layout.fillWidth: true
                    text: Players.has ? (Players.title || root.player.identity) : "Nothing playing"
                    font.pixelSize: Style.fontSizes.larger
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

                SeekBar {
                    id: seekBar

                    Layout.fillWidth: true
                    enabled: root.player?.canSeek ?? false
                }

                RowLayout {
                    StyledText {
                        Layout.fillWidth: true
                        text: root.clock(seekBar.value * Players.length)
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }

                    StyledText {
                        text: root.clock(Players.length)
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            RowLayout {
                id: controls

                Layout.alignment: Qt.AlignHCenter
                spacing: Style.spacing.small
                enabled: Players.has

                IconButton {
                    visible: root.player?.shuffleSupported ?? false
                    size: root.control
                    glyphSize: Style.iconSizes.larger
                    icon: Icons.shuffle
                    filled: root.player?.shuffle ?? false
                    onClicked: root.player.shuffle = !root.player.shuffle
                }

                IconButton {
                    size: root.control
                    glyphSize: Style.iconSizes.larger
                    fill: 1
                    icon: Icons.previous
                    onClicked: Players.previous()
                }

                // Round while paused, squarer while playing, as caelestia's.
                Rectangle {
                    implicitWidth: Math.round(root.control * 1.6)
                    implicitHeight: root.control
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
                    size: root.control
                    glyphSize: Style.iconSizes.larger
                    fill: 1
                    icon: Icons.next
                    onClicked: Players.next()
                }

                // None, then the playlist, then the track.
                IconButton {
                    visible: root.player?.loopSupported ?? false
                    size: root.control
                    glyphSize: Style.iconSizes.larger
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

    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: Math.round(Theme.fontSize * 24)

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Style.padding.large
            spacing: Style.spacing.normal

            ColumnLayout {
                Layout.fillWidth: true
                visible: Players.list.length > 0
                spacing: Style.spacing.small / 2

                Repeater {
                    model: Players.list

                    PlayerRow {}
                }
            }

            LyricsStage {
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }
}
