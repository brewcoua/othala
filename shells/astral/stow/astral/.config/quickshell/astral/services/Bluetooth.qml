pragma Singleton

// BlueZ, through Quickshell's own D-Bus client: the default adapter and the
// devices it knows, connected first, then paired, then by name.

import QtQuick
import Quickshell
import Quickshell.Bluetooth

Singleton {
    id: root

    readonly property var adapter: Bluetooth.defaultAdapter
    readonly property bool available: root.adapter !== null
    readonly property bool enabled: root.adapter?.enabled ?? false
    readonly property bool scanning: root.adapter?.discovering ?? false

    readonly property var devices: Bluetooth.devices.values.slice().sort((a, b) => (b.connected - a.connected) || (b.paired - a.paired) || a.name.localeCompare(b.name))
    readonly property var connected: root.devices.filter(d => d.connected)

    function setEnabled(on: bool): void {
        if (root.available)
            root.adapter.enabled = on;
    }

    function setScanning(on: bool): void {
        if (root.enabled)
            root.adapter.discovering = on;
    }

    // Connect what is not connected, pairing first if it never was.
    function toggle(device: var): void {
        if (device.connected)
            device.disconnect();
        else if (device.paired)
            device.connect();
        else
            device.pair();
    }
}
