// Bluetooth: the adapter, the devices it knows, and the ones discovery
// finds. Clicking a known device connects or disconnects it; clicking a
// found one pairs, trusts and connects it. When pairing needs a code, the
// agent's question (Bluetooth.request) sits on top until it is answered.

import QtQuick
import QtQuick.Layouts
// Qualified: unqualified, its Bluetooth singleton hides the service.
import Quickshell.Bluetooth as Bluez
import qs.lib.services
import qs.services
import qs.lib.components
import qs.lib.settings.bluetooth

Flickable {
    id: root

    implicitHeight: content.implicitHeight
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    // Discovering only while the page is open: scanning costs power.
    Component.onCompleted: Bluetooth.setScanning(true)
    Component.onDestruction: Bluetooth.setScanning(false)

    // And from the moment it is switched on, if that happens here.
    Connections {
        target: Bluetooth

        function onEnabledChanged(): void {
            Bluetooth.setScanning(Bluetooth.enabled);
        }
    }

    // What a device is doing, or failing that what it is.
    function describe(device: var): string {
        if (device.pairing)
            return "Pairing…";
        if (device.state === Bluez.BluetoothDeviceState.Connecting)
            return "Connecting…";
        if (device.state === Bluez.BluetoothDeviceState.Disconnecting)
            return "Disconnecting…";
        if (device.connected)
            return device.batteryAvailable ? "Connected · " + Math.round(device.battery * 100) + "%" : "Connected";
        return device.paired ? "Paired" : "";
    }

    function busy(device: var): bool {
        return device.pairing || device.state === Bluez.BluetoothDeviceState.Connecting || device.state === Bluez.BluetoothDeviceState.Disconnecting;
    }

    ColumnLayout {
        id: content

        width: root.width
        spacing: Style.spacing.small

        // The agent's question.
        PairingPrompt {}

        ListItem {
            Layout.fillWidth: true
            icon: Bluetooth.enabled ? Icons.bluetooth : Icons.bluetoothOff
            title: Bluetooth.adapter?.name ?? "Bluetooth"
            subtitle: Bluetooth.enabled ? "On" : "Off"
            onClicked: Bluetooth.setEnabled(!Bluetooth.enabled)

            Switch {
                checked: Bluetooth.enabled
                onToggled: on => Bluetooth.setEnabled(on)
            }
        }

        StyledText {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            visible: !Bluetooth.enabled
            text: "Bluetooth is off"
            color: Theme.c.on_surface_dim
        }

        SectionHeader {
            visible: Bluetooth.enabled && Bluetooth.known.length > 0
            text: "My devices"
        }

        Repeater {
            model: Bluetooth.enabled ? Bluetooth.known : []

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: modelData.connected ? Icons.bluetoothConnected : Icons.bluetooth
                title: modelData.name
                subtitle: root.describe(modelData)
                active: modelData.connected
                onClicked: Bluetooth.toggle(modelData)

                Spinner {
                    visible: root.busy(modelData)
                }

                IconButton {
                    visible: !root.busy(modelData)
                    icon: Icons.forget
                    onClicked: Bluetooth.forget(modelData)
                }
            }
        }

        SectionHeader {
            visible: Bluetooth.enabled
            text: "Available"

            Spinner {
                visible: Bluetooth.scanning
            }

            IconButton {
                visible: !Bluetooth.scanning
                icon: Icons.refresh
                onClicked: Bluetooth.setScanning(true)
            }
        }

        StyledText {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            visible: Bluetooth.enabled && Bluetooth.found.length === 0
            text: Bluetooth.scanning ? "Searching…" : "Nothing found"
            color: Theme.c.on_surface_dim
        }

        Repeater {
            model: Bluetooth.enabled ? Bluetooth.found : []

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: Icons.bluetooth
                title: modelData.name
                subtitle: root.describe(modelData) || "Click to pair"
                onClicked: Bluetooth.toggle(modelData)

                Spinner {
                    visible: root.busy(modelData)
                }
            }
        }
    }
}
