import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.network
import qs.services

SettingsPage {
    title: "Network"

    Component.onCompleted: Network.viewers++
    Component.onDestruction: Network.viewers--

    StyledText {
        Layout.fillWidth: true
        visible: Network.error !== ""
        text: Network.error
        color: Theme.c.error
        wrapMode: Text.Wrap
    }

    SectionHeader {
        text: "Wi-Fi"

        Spinner {
            visible: Network.scanning
        }

        Switch {
            checked: Network.wifiEnabled
            onToggled: on => Network.setWifi(on)
        }
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: !Network.wifiEnabled || Network.networks.length === 0
        text: Network.wifiEnabled ? "Searching…" : "Wi-Fi is off"
        color: Theme.c.on_surface_dim
    }

    Repeater {
        model: Network.wifiEnabled ? Network.networks : []

        WifiRow {
            required property var modelData

            network: modelData
        }
    }

    HiddenNetwork {
        visible: Network.wifiEnabled
    }

    SectionHeader {
        visible: Network.ethernet.length > 0
        text: "Wired"
    }

    Repeater {
        model: Network.ethernet

        ListItem {
            required property var modelData

            readonly property bool up: modelData.state === "connected"

            Layout.fillWidth: true
            icon: Icons.wired
            title: modelData.connection || modelData.device
            subtitle: modelData.device + " · " + modelData.state
            active: up
            onClicked: Network.setDevice(modelData.device, !up)

            Spinner {
                visible: Network.busy === modelData.device
            }

            Chip {
                visible: Network.busy !== modelData.device
                text: up ? "Disconnect" : "Connect"
                onClicked: Network.setDevice(modelData.device, !up)
            }
        }
    }

    SectionHeader {
        visible: Network.vpns.length > 0
        text: "VPN"
    }

    Repeater {
        model: Network.vpns

        ListItem {
            required property var modelData

            Layout.fillWidth: true
            icon: Icons.vpn
            title: modelData.name
            subtitle: modelData.active ? "Connected" : ""
            active: modelData.active
            onClicked: Network.setVpn(modelData, !modelData.active)

            Spinner {
                visible: Network.busy === modelData.name
            }

            Switch {
                visible: Network.busy !== modelData.name
                checked: modelData.active
                onToggled: on => Network.setVpn(modelData, on)
            }
        }
    }

    Details {}

    SectionHeader {
        text: "Airplane mode"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.airplane
        title: "Airplane mode"
        subtitle: "Turns off Wi-Fi and Bluetooth"
        active: Airplane.enabled
        onClicked: Airplane.setEnabled(!Airplane.enabled)

        Switch {
            checked: Airplane.enabled
            onToggled: on => Airplane.setEnabled(on)
        }
    }
}
