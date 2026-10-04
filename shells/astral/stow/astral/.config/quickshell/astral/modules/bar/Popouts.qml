// What hovering a bar module opens beside the bar (Ui.popout): a network,
// Bluetooth or audio page from the control centre, the battery and power
// profiles, a live preview of the focused window, the playing track, or a
// tray item's menu.
// Drawers.qml hangs it from the bar, level with the module, and holds
// `name` and `about` (Ui.popout, Ui.popoutData) while it slides shut.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell
import Quickshell.Services.Mpris
import Quickshell.Services.UPower
import Quickshell.Wayland
import Quickshell.Widgets
import qs.services
import qs.components
import qs.modules.utilities

Item {
    id: root

    property string name: ""
    property var about: null
    property real maxHeight: 0

    readonly property var titles: ({
            "network": "Network",
            "bluetooth": "Bluetooth",
            "audio": "Audio",
            "battery": "Battery"
        })

    implicitWidth: Math.round(Theme.fontSize * 24)
    implicitHeight: Math.min(root.maxHeight, column.implicitHeight + 2 * Theme.padding.large)

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Theme.padding.large
        spacing: Theme.spacing.normal

        StyledText {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.titles[root.name] ?? ""
            font.pixelSize: Theme.fontSizes.larger
            font.bold: true
        }

        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            sourceComponent: {
                switch (root.name) {
                case "network":
                    return network;
                case "bluetooth":
                    return bluetooth;
                case "audio":
                    return audio;
                case "battery":
                    return battery;
                case "activewindow":
                    return activeWindow;
                case "media":
                    return media;
                case "traymenu":
                    return trayMenu;
                default:
                    return null;
                }
            }
        }
    }

    Component {
        id: network

        NetworkPage {}
    }

    Component {
        id: bluetooth

        BluetoothPage {}
    }

    Component {
        id: audio

        ColumnLayout {
            spacing: Theme.spacing.normal

            Slider {
                Layout.fillWidth: true
                icon: Icons.volume(Audio.volume, Audio.muted)
                value: Audio.muted ? 0 : Audio.volume
                onMoved: v => Audio.setVolume(v)
                onIconClicked: Audio.toggleMute()
            }

            AudioPage {
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }

    Component {
        id: battery

        ColumnLayout {
            id: profiles

            spacing: Theme.spacing.normal

            readonly property var order: Power.hasPerformance ? [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance] : [PowerProfile.PowerSaver, PowerProfile.Balanced]

            RowLayout {
                visible: Battery.present
                spacing: Theme.spacing.small

                Glyph {
                    text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
                    color: Battery.low ? Theme.c.error : Theme.c.primary
                }

                StyledText {
                    text: Math.round(Battery.percentage) + "%"
                    font.bold: true
                }

                StyledText {
                    Layout.fillWidth: true
                    text: Battery.timeText()
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                spacing: Theme.spacing.small

                Repeater {
                    model: profiles.order

                    Chip {
                        required property int modelData

                        Layout.fillWidth: true
                        glyph: modelData === PowerProfile.PowerSaver ? Icons.powerSaver : (modelData === PowerProfile.Performance ? Icons.performance : Icons.balanced)
                        text: PowerProfile.toString(modelData)
                        selected: Power.profile === modelData
                        onClicked: Power.setProfile(modelData)
                    }
                }
            }
        }
    }

    Component {
        id: activeWindow

        ColumnLayout {
            readonly property var toplevel: Hypr.activeToplevel

            spacing: Theme.spacing.small

            ScreencopyView {
                Layout.fillWidth: true
                Layout.preferredHeight: hasContent ? width * sourceSize.height / sourceSize.width : width * 9 / 16
                captureSource: parent.toplevel?.wayland ?? null
                live: true
            }

            StyledText {
                Layout.fillWidth: true
                text: parent.toplevel?.title ?? ""
                font.bold: true
                elide: Text.ElideRight
            }

            StyledText {
                Layout.fillWidth: true
                text: Hypr.appId(parent.toplevel)
                color: Theme.c.on_surface_dim
                elide: Text.ElideRight
            }
        }
    }

    // A small player: which application is playing, with a button to step to
    // the next one, the cover with the track's progress arched over it, the
    // track beside it, and the controls under both. The seek bar, lyrics and
    // player list stay in the dashboard.
    Component {
        id: media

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
                    duration: Theme.anim.durations.large
                }
            }

            spacing: Theme.spacing.normal

            // Position is not signalled; poll it while the popout is open.
            Timer {
                interval: 500
                running: Players.playing
                repeat: true
                triggeredOnStart: true
                onTriggered: Players.tick()
            }

            RowLayout {
                spacing: Theme.spacing.small

                Item {
                    implicitWidth: Theme.iconSize
                    implicitHeight: Theme.iconSize

                    IconImage {
                        anchors.fill: parent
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
                    size: Math.round(Theme.iconSize * 1.6)
                    icon: Icons.swap
                    onClicked: Players.choose(Players.list[(Players.list.indexOf(player.mpris) + 1) % Players.list.length])
                }
            }

            RowLayout {
                spacing: Theme.spacing.normal

                Item {
                    id: disc

                    readonly property real thickness: Math.round(Theme.fontSize * 0.45)
                    readonly property real gap: Theme.spacing.small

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
                            font.pixelSize: Theme.iconSize * 2
                            color: Theme.c.on_surface_dim
                        }
                    }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignVCenter
                    spacing: Theme.spacing.small / 2

                    StyledText {
                        Layout.fillWidth: true
                        text: Players.title || "Unknown title"
                        font.pixelSize: Theme.fontSizes.larger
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
                        font.pixelSize: Theme.fontSizes.small
                        color: Theme.c.on_surface_dim
                        elide: Text.ElideRight
                    }
                }
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: Theme.spacing.small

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
                    radius: Players.playing ? Theme.rounding.normal : height / 2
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
                        font.pixelSize: Math.round(player.control * 0.6)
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
    }

    // A tray item's menu. A submenu replaces the list, with a way back.
    Component {
        id: trayMenu

        ColumnLayout {
            id: menu

            property var stack: [root.about?.menu ?? null]

            spacing: 0

            QsMenuOpener {
                id: opener

                menu: menu.stack[menu.stack.length - 1]
            }

            ListItem {
                Layout.fillWidth: true
                visible: menu.stack.length > 1
                icon: Icons.back
                title: "Back"
                onClicked: menu.stack = menu.stack.slice(0, -1)
            }

            Repeater {
                model: opener.children

                Item {
                    id: entry

                    required property QsMenuEntry modelData

                    Layout.fillWidth: true
                    implicitHeight: entry.modelData.isSeparator ? Theme.spacing.normal : row.implicitHeight

                    Rectangle {
                        visible: entry.modelData.isSeparator
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width
                        height: Theme.border
                        color: Theme.c.border
                    }

                    ListItem {
                        id: row

                        visible: !entry.modelData.isSeparator
                        width: parent.width
                        enabled: entry.modelData.enabled
                        opacity: enabled ? 1 : 0.4
                        title: entry.modelData.text
                        active: entry.modelData.checkState === Qt.Checked
                        onClicked: {
                            if (entry.modelData.hasChildren) {
                                menu.stack = menu.stack.concat([entry.modelData]);
                            } else {
                                entry.modelData.triggered();
                                Ui.closePopout();
                            }
                        }

                        Glyph {
                            visible: entry.modelData.hasChildren
                            text: Icons.forward
                        }
                    }
                }
            }
        }
    }
}
