pragma Singleton

// Airplane mode: every radio soft-blocked through rfkill, Wi-Fi and
// Bluetooth alike, as the kernel sees them rather than as NetworkManager or
// BlueZ do. /dev/rfkill is writable by the active seat's user, so no
// privileges are asked for. `rfkill event` prints a line on every change,
// including those made elsewhere, and each one triggers a re-read.
//
// BlueZ powers the adapter back on when its radio is unblocked, whatever it
// was before, so Bluetooth that was off going in is turned off again coming
// out. That is remembered only while the shell runs.

import QtQuick
import Quickshell
import Quickshell.Io
import qs.services

Singleton {
    id: root

    // On only when there is a radio and every one is blocked.
    property bool enabled: false

    property bool bluetoothWasOff: false

    function setEnabled(on: bool): void {
        if (on)
            root.bluetoothWasOff = !Bluetooth.enabled;
        else if (root.bluetoothWasOff)
            settle.restart();
        Quickshell.execDetached(["rfkill", on ? "block" : "unblock", "all"]);
    }

    // Waits for BlueZ to power the adapter up, for as long as it could take;
    // an adapter that stays off needs nothing done.
    Timer {
        id: settle

        interval: 5000
        onTriggered: root.bluetoothWasOff = false
    }

    Connections {
        target: Bluetooth
        enabled: settle.running

        function onEnabledChanged(): void {
            if (!Bluetooth.enabled)
                return;
            Bluetooth.setEnabled(false);
            settle.stop();
            root.bluetoothWasOff = false;
        }
    }

    Process {
        command: ["rfkill", "event"]
        running: true
        stdout: SplitParser {
            onRead: read.running = true
        }
    }

    Process {
        id: read

        command: ["rfkill", "-J"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: {
                const devices = JSON.parse(this.text || "{}").rfkilldevices ?? [];
                root.enabled = devices.length > 0 && devices.every(d => d.soft === "blocked");
            }
        }
    }
}
