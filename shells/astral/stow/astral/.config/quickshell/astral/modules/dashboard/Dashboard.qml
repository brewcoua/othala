// The dashboard: the time and a calendar, what is playing, and a controls
// card — machine load, quick toggles, shortcuts into the switcher, the
// utilities pages and the session. Hangs from the frame's top edge
// (Drawers.qml); the clock opens it.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets
import Quickshell.Services.UPower
import qs.services
import qs.components

Item {
    id: root

    property bool shown: false

    implicitWidth: row.implicitWidth + 2 * Look.padding.large
    implicitHeight: row.implicitHeight + 2 * Look.padding.large

    Keys.onEscapePressed: Ui.closeAll()

    Binding {
        target: SysStats
        property: "active"
        value: root.shown
    }

    Timer {
        interval: 1000
        running: root.shown && Players.playing
        repeat: true
        onTriggered: Players.tick()
    }

    SystemClock {
        id: clock

        precision: SystemClock.Minutes
    }

    component Card: Rectangle {
        color: Look.layer(1)
        radius: Look.rounding.normal
    }

    // One reading: icon, a thin bar, the number.
    component Stat: RowLayout {
        id: stat

        property real value: 0
        property string icon: ""
        property string label: ""

        Layout.fillWidth: true
        spacing: Look.spacing.small

        Glyph {
            text: stat.icon
            color: Look.c.on_surface_dim
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 6
            radius: 3
            color: Look.layer(3)

            Rectangle {
                width: parent.width * Math.max(0, Math.min(1, stat.value))
                height: parent.height
                radius: parent.radius
                color: Look.c.primary

                Behavior on width {
                    Anim {}
                }
            }
        }

        StyledText {
            Layout.preferredWidth: Math.round(Look.fontSize * 4.5)
            text: stat.label
            horizontalAlignment: Text.AlignRight
            font.pixelSize: Look.fontSizes.small
            color: Look.c.on_surface_dim
        }
    }

    // A square button: an icon over a short label, filled while `on`.
    component Tile: Rectangle {
        id: tile

        property string icon: ""
        property string label: ""
        property bool on: false

        signal clicked

        readonly property color foreground: tile.on ? Look.c.on_primary : Look.c.on_surface

        Layout.fillWidth: true
        // Equal and small, so the grid splits its width evenly.
        implicitWidth: Look.iconSize
        implicitHeight: tileBody.implicitHeight + 2 * Look.padding.normal
        radius: Look.rounding.normal
        color: tile.on ? Look.c.primary : Look.layer(2)

        Behavior on color {
            CAnim {}
        }

        ColumnLayout {
            id: tileBody

            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.margins: Look.padding.small
            spacing: Look.spacing.small / 2

            Glyph {
                Layout.alignment: Qt.AlignHCenter
                text: tile.icon
                fill: tile.on ? 1 : 0
                color: tile.foreground
            }

            StyledText {
                Layout.fillWidth: true
                text: tile.label
                horizontalAlignment: Text.AlignHCenter
                elide: Text.ElideRight
                font.pixelSize: Look.fontSizes.small
                color: tile.foreground
            }
        }

        StateLayer {
            colour: tile.foreground
            onClicked: tile.clicked()
        }
    }

    RowLayout {
        id: row

        anchors.centerIn: parent
        spacing: Look.spacing.normal

        // Time, date and the month.
        Card {
            Layout.fillHeight: true
            implicitWidth: when.implicitWidth + 2 * Look.padding.large
            implicitHeight: when.implicitHeight + 2 * Look.padding.large

            ColumnLayout {
                id: when

                anchors.centerIn: parent
                spacing: Look.spacing.small

                StyledText {
                    text: Qt.formatDateTime(clock.date, "HH:mm")
                    font.pixelSize: Look.fontSizes.extraLarge
                    font.bold: true
                    color: Look.c.primary
                }

                StyledText {
                    text: Qt.formatDateTime(clock.date, "dddd d MMMM")
                    color: Look.c.on_surface_dim
                }

                DayOfWeekRow {
                    Layout.fillWidth: true
                    delegate: StyledText {
                        required property string shortName

                        text: shortName.slice(0, 2)
                        horizontalAlignment: Text.AlignHCenter
                        font.pixelSize: Look.fontSizes.small
                        color: Look.c.on_surface_dim
                    }
                }

                MonthGrid {
                    id: grid

                    Layout.fillWidth: true
                    month: clock.date.getMonth()
                    year: clock.date.getFullYear()

                    delegate: Rectangle {
                        required property var model

                        readonly property bool today: model.today

                        implicitWidth: Look.iconSize + Look.padding.small * 2
                        implicitHeight: implicitWidth
                        radius: height / 2
                        color: today ? Look.c.primary : "transparent"

                        StyledText {
                            anchors.centerIn: parent
                            text: parent.model.day
                            font.pixelSize: Look.fontSizes.small
                            color: parent.today ? Look.c.on_primary : (parent.model.month === grid.month ? Look.c.on_surface : Look.c.on_surface_dim)
                            opacity: parent.model.month === grid.month ? 1 : 0.5
                        }
                    }
                }
            }
        }

        // What is playing.
        Card {
            Layout.fillHeight: true
            implicitWidth: Math.round(Look.fontSize * 18)

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Look.padding.large
                spacing: Look.spacing.small

                ClippingRectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Look.rounding.small
                    color: Look.layer(2)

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
                        font.pixelSize: Look.iconSize * 2
                        color: Look.c.on_surface_dim
                    }
                }

                StyledText {
                    Layout.fillWidth: true
                    text: Players.has ? (Players.title || Players.active.identity) : "Nothing playing"
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: Players.artist !== ""
                    text: Players.artist
                    color: Look.c.on_surface_dim
                    horizontalAlignment: Text.AlignHCenter
                }

                Rectangle {
                    Layout.fillWidth: true
                    visible: Players.length > 0
                    implicitHeight: 4
                    radius: 2
                    color: Look.layer(3)

                    Rectangle {
                        width: parent.width * Math.min(1, Players.position / Math.max(1, Players.length))
                        height: parent.height
                        radius: parent.radius
                        color: Look.c.primary
                    }
                }

                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: Look.spacing.small
                    enabled: Players.has

                    IconButton {
                        icon: Icons.previous
                        onClicked: Players.previous()
                    }

                    IconButton {
                        icon: Players.playing ? Icons.pause : Icons.play
                        filled: true
                        size: Look.iconSize + 2 * Look.padding.normal
                        onClicked: Players.playPause()
                    }

                    IconButton {
                        icon: Icons.next
                        onClicked: Players.next()
                    }
                }
            }
        }

        // How hard the machine is working, kept to three thin bars, then
        // quick toggles and the ways into the rest of the shell.
        Card {
            Layout.fillHeight: true
            implicitWidth: Math.round(Look.fontSize * 24)
            implicitHeight: controls.implicitHeight + 2 * Look.padding.large

            ColumnLayout {
                id: controls

                anchors.fill: parent
                anchors.margins: Look.padding.large
                spacing: Look.spacing.normal

                Stat {
                    value: SysStats.cpu
                    icon: Icons.cpu
                    label: Math.round(SysStats.cpu * 100) + "%"
                }

                Stat {
                    value: SysStats.memory
                    icon: Icons.ram
                    label: (SysStats.memoryUsed / 1073741824).toFixed(1) + " GiB"
                }

                Stat {
                    value: SysStats.disk
                    icon: Icons.disk
                    label: Math.round(SysStats.disk * 100) + "%"
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 3
                    rowSpacing: Look.spacing.small
                    columnSpacing: Look.spacing.small

                    Tile {
                        icon: Network.wifiEnabled ? Icons.wifi : Icons.wifiOff
                        label: "Wi-Fi"
                        on: Network.wifiEnabled
                        onClicked: Network.setWifi(!Network.wifiEnabled)
                    }

                    Tile {
                        visible: Bluetooth.available
                        icon: Bluetooth.enabled ? Icons.bluetooth : Icons.bluetoothOff
                        label: "Bluetooth"
                        on: Bluetooth.enabled
                        onClicked: Bluetooth.setEnabled(!Bluetooth.enabled)
                    }

                    Tile {
                        icon: Icons.dnd
                        label: "Do not disturb"
                        on: Notifs.dnd
                        onClicked: Notifs.dnd = !Notifs.dnd
                    }

                    Tile {
                        icon: Icons.nightLight
                        label: "Night light"
                        on: NightLight.enabled
                        onClicked: NightLight.enabled = !NightLight.enabled
                    }

                    Tile {
                        icon: Icons.caffeine
                        label: "Keep awake"
                        on: Power.inhibitIdle
                        onClicked: Power.inhibitIdle = !Power.inhibitIdle
                    }

                    // Cycles saver, balanced and, where there is one, performance.
                    Tile {
                        readonly property var order: Power.hasPerformance ? [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance] : [PowerProfile.PowerSaver, PowerProfile.Balanced]

                        icon: Power.profile === PowerProfile.PowerSaver ? Icons.powerSaver : (Power.profile === PowerProfile.Performance ? Icons.performance : Icons.balanced)
                        label: PowerProfile.toString(Power.profile)
                        on: Power.profile !== PowerProfile.Balanced
                        onClicked: Power.setProfile(order[(order.indexOf(Power.profile) + 1) % order.length])
                    }

                    Tile {
                        icon: Icons.palette
                        label: "Looks"
                        onClicked: Ui.showPage("switcher", "looks")
                    }

                    Tile {
                        icon: Icons.wallpaper
                        label: "Wallpapers"
                        onClicked: Ui.showPage("switcher", "wallpapers")
                    }

                    Tile {
                        icon: Icons.display
                        label: "Displays"
                        onClicked: {
                            Monitors.refresh();
                            Ui.showPage("utilities", "displays");
                        }
                    }

                    Tile {
                        icon: Icons.headphones
                        label: "Audio"
                        onClicked: Ui.showPage("utilities", "audio")
                    }

                    Tile {
                        icon: Icons.lock
                        label: "Lock"
                        onClicked: Session.lock()
                    }

                    Tile {
                        icon: Icons.power
                        label: "Power"
                        onClicked: Ui.show("session")
                    }
                }
            }
        }
    }
}
