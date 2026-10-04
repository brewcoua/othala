// The control centre: sliders and quick toggles up front, and a page each
// for networks, Bluetooth, audio devices and displays. Hangs from the
// frame's right edge (Drawers.qml), and opens on hover of its lower part.

import QtQuick
import QtQuick.Layouts
import Quickshell.Services.UPower
import qs.services
import qs.components

Item {
    id: root

    property bool shown: false
    property real maxHeight: 0
    // "" for the front page, else the name of one of the pages below.
    property string page: ""

    readonly property var titles: ({
            "network": "Network",
            "bluetooth": "Bluetooth",
            "audio": "Audio devices",
            "displays": "Displays"
        })

    implicitWidth: Math.round(Theme.fontSize * 30)
    implicitHeight: Math.min(root.maxHeight, column.implicitHeight + 2 * Theme.padding.large)

    onShownChanged: {
        if (!root.shown)
            root.page = "";
    }

    Keys.onEscapePressed: {
        if (root.page !== "")
            root.page = "";
        else
            Ui.closeAll();
    }

    component Tile: Rectangle {
        id: tile

        property string icon: ""
        property string label: ""
        property string detail: ""
        property bool on: false
        property string opens: ""

        signal toggled

        Layout.fillWidth: true
        implicitHeight: Theme.iconSize * 2 + 2 * Theme.padding.small
        radius: Theme.rounding.normal
        color: tile.on ? Theme.c.primary : Theme.layer(2)

        Behavior on color {
            CAnim {}
        }

        StateLayer {
            colour: tile.on ? Theme.c.on_primary : Theme.c.on_surface
            onClicked: tile.toggled()
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.padding.larger
            anchors.rightMargin: Theme.padding.small
            spacing: Theme.spacing.small

            Glyph {
                text: tile.icon
                fill: tile.on ? 1 : 0
                color: tile.on ? Theme.c.on_primary : Theme.c.on_surface
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    text: tile.label
                    font.bold: true
                    color: tile.on ? Theme.c.on_primary : Theme.c.on_surface
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: tile.detail !== ""
                    text: tile.detail
                    font.pixelSize: Theme.fontSizes.small
                    color: tile.on ? Theme.c.on_primary : Theme.c.on_surface_dim
                }
            }

            IconButton {
                visible: tile.opens !== ""
                icon: Icons.forward
                onClicked: root.page = tile.opens
            }
        }
    }

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Theme.padding.large
        spacing: Theme.spacing.normal

        // A page's header: back, and its name.
        RowLayout {
            visible: root.page !== ""
            spacing: Theme.spacing.small

            IconButton {
                icon: Icons.back
                onClicked: root.page = ""
            }

            StyledText {
                Layout.fillWidth: true
                text: root.titles[root.page] ?? ""
                font.pixelSize: Theme.fontSizes.larger
                font.bold: true
            }
        }

        // The front page.
        ColumnLayout {
            visible: root.page === ""
            spacing: Theme.spacing.normal

            Slider {
                Layout.fillWidth: true
                icon: Icons.volume(Audio.volume, Audio.muted)
                value: Audio.muted ? 0 : Audio.volume
                onMoved: v => Audio.setVolume(v)
                onIconClicked: Audio.toggleMute()
            }

            Slider {
                Layout.fillWidth: true
                visible: Audio.sourceReady
                icon: Audio.sourceMuted ? Icons.micOff : Icons.mic
                value: Audio.sourceMuted ? 0 : Audio.sourceVolume
                onMoved: v => Audio.setSourceVolume(v)
                onIconClicked: Audio.toggleSourceMute()
            }

            Slider {
                Layout.fillWidth: true
                visible: Brightness.available
                icon: Icons.brightness
                value: Brightness.percent / 100
                onMoved: v => Brightness.set(Math.round(v * 100))
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                rowSpacing: Theme.spacing.small
                columnSpacing: Theme.spacing.small

                Tile {
                    icon: Network.wired ? Icons.wired : (Network.wifiEnabled ? Icons.wifi : Icons.wifiOff)
                    label: "Network"
                    detail: [Network.wired ? "Wired" : (Network.active?.ssid ?? ""), Network.vpnActive ? "VPN" : ""].filter(s => s !== "").join(" · ")
                    // Wired or Wi-Fi, so the page decides what a click toggles.
                    on: Network.wired || Network.active !== null
                    opens: "network"
                    onToggled: root.page = "network"
                }

                Tile {
                    visible: Bluetooth.available
                    icon: Bluetooth.connected.length > 0 ? Icons.bluetoothConnected : (Bluetooth.enabled ? Icons.bluetooth : Icons.bluetoothOff)
                    label: "Bluetooth"
                    detail: Bluetooth.connected.length === 1 ? Bluetooth.connected[0].name : (Bluetooth.connected.length > 1 ? Bluetooth.connected.length + " devices" : "")
                    on: Bluetooth.enabled
                    opens: "bluetooth"
                    onToggled: Bluetooth.setEnabled(!Bluetooth.enabled)
                }

                Tile {
                    icon: Icons.dnd
                    label: "Do not disturb"
                    on: Notifs.dnd
                    onToggled: Notifs.dnd = !Notifs.dnd
                }

                Tile {
                    icon: Icons.nightLight
                    label: "Night light"
                    on: NightLight.enabled
                    onToggled: NightLight.enabled = !NightLight.enabled
                }

                Tile {
                    icon: Icons.caffeine
                    label: "Keep awake"
                    on: Power.inhibitIdle
                    onToggled: Power.inhibitIdle = !Power.inhibitIdle
                }

                // Cycles saver, balanced and, where there is one, performance.
                Tile {
                    readonly property var order: Power.hasPerformance ? [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance] : [PowerProfile.PowerSaver, PowerProfile.Balanced]

                    icon: Power.profile === PowerProfile.PowerSaver ? Icons.powerSaver : (Power.profile === PowerProfile.Performance ? Icons.performance : Icons.balanced)
                    label: "Power"
                    detail: PowerProfile.toString(Power.profile)
                    on: Power.profile !== PowerProfile.Balanced
                    onToggled: Power.setProfile(order[(order.indexOf(Power.profile) + 1) % order.length])
                }
            }

            ListItem {
                Layout.fillWidth: true
                icon: Icons.headphones
                title: "Audio devices"
                subtitle: Audio.sinkName
                onClicked: root.page = "audio"

                Glyph {
                    text: Icons.forward
                }
            }

            ListItem {
                Layout.fillWidth: true
                icon: Icons.display
                title: "Displays"
                subtitle: Monitors.list.filter(m => !m.disabled).length + " active"
                onClicked: {
                    Monitors.refresh();
                    root.page = "displays";
                }

                Glyph {
                    text: Icons.forward
                }
            }

            ListItem {
                Layout.fillWidth: true
                icon: Icons.palette
                title: "Themes"
                subtitle: Theme.themeName
                onClicked: Ui.prompt(">theme ")

                Glyph {
                    text: Icons.forward
                }
            }
        }

        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            active: root.page !== ""
            visible: active
            source: {
                switch (root.page) {
                case "network":
                    return "NetworkPage.qml";
                case "bluetooth":
                    return "BluetoothPage.qml";
                case "audio":
                    return "AudioPage.qml";
                case "displays":
                    return "DisplaysPage.qml";
                default:
                    return "";
                }
            }
        }
    }
}
