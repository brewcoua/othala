// Bluetooth: the adapter, discovery, and every device it knows or finds.
// Clicking a device connects it, pairing first if it never was, or
// disconnects it.

import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components

Flickable {
    id: root

    implicitHeight: content.implicitHeight
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    // Discovering only while the page is open: scanning costs power.
    Component.onCompleted: Bluetooth.setScanning(true)
    Component.onDestruction: Bluetooth.setScanning(false)

    ColumnLayout {
        id: content

        width: root.width
        spacing: Look.spacing.small

        ListItem {
            Layout.fillWidth: true
            icon: Bluetooth.enabled ? Icons.bluetooth : Icons.bluetoothOff
            title: "Bluetooth"
            subtitle: Bluetooth.scanning ? "Looking for devices" : ""
            onClicked: Bluetooth.setEnabled(!Bluetooth.enabled)

            Switch {
                checked: Bluetooth.enabled
                onToggled: on => Bluetooth.setEnabled(on)
            }
        }

        Repeater {
            model: Bluetooth.enabled ? Bluetooth.devices : []

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: modelData.connected ? Icons.bluetoothConnected : Icons.bluetooth
                title: modelData.name || modelData.address
                subtitle: {
                    if (modelData.connected)
                        return modelData.batteryAvailable ? "Connected · " + Math.round(modelData.battery * 100) + "%" : "Connected";
                    return modelData.paired ? "Paired" : "";
                }
                active: modelData.connected
                onClicked: Bluetooth.toggle(modelData)
            }
        }
    }
}
