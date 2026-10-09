pragma Singleton

// BlueZ, through Quickshell's own D-Bus client: the default adapter, the
// devices it knows (connected first, then by name) and those discovery finds.
//
// Quickshell registers no pairing agent, and without one BlueZ can only pair
// devices that ask nothing. So a `bluetoothctl` runs alongside, made the
// default agent; its passkey and PIN prompts land in `request` for the
// Bluetooth page to show, and the answer goes back on its stdin. Its prompts
// end without a newline and come wrapped in colour codes, hence the raw
// chunks and the buffer.

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Bluetooth

Singleton {
    id: root

    readonly property var adapter: Bluetooth.defaultAdapter
    readonly property bool available: root.adapter !== null
    readonly property bool enabled: root.adapter?.enabled ?? false
    readonly property bool scanning: root.adapter?.discovering ?? false

    readonly property var devices: Bluetooth.devices.values.slice().sort((a, b) => (b.connected - a.connected) || a.name.localeCompare(b.name))
    readonly property var known: root.devices.filter(d => d.paired || d.connected)
    // Discovered, never paired, and named: a nameless address is noise.
    readonly property var found: root.devices.filter(d => !d.paired && !d.connected && d.deviceName !== "")
    readonly property var connected: root.devices.filter(d => d.connected)

    // What the agent is asking, or null. `kind` is "confirm" (does `value`
    // match the device), "pin" or "passkey" (type one in), "display" (type
    // `value` on the device) or "authorize" (allow it, `value` naming what).
    property var request: null

    // A device being paired here, to connect once pairing succeeds.
    property var pairing: null

    // A device being connected from here, to report if it falls back.
    property var connecting: null

    // Why the last pair or connect failed, or "". BlueZ reports no reason
    // through Quickshell, only that the device went back to where it was.
    property string error: ""

    function setEnabled(on: bool): void {
        if (root.available)
            root.adapter.enabled = on;
    }

    function setScanning(on: bool): void {
        if (root.enabled && root.scanning !== on)
            root.adapter.discovering = on;
    }

    function setDiscoverable(on: bool): void {
        if (root.enabled)
            root.adapter.discoverable = on;
    }

    // Connect what is not connected, pairing first if it never was.
    function toggle(device: var): void {
        root.error = "";
        if (device.connected)
            device.disconnect();
        else if (device.paired) {
            root.connecting = device;
            device.connect();
        } else {
            root.pairing = device;
            device.trusted = true;
            device.pair();
        }
    }

    function forget(device: var): void {
        device.forget();
    }

    function answer(reply: string): void {
        agent.write(reply + "\n");
        root.request = null;
    }

    Connections {
        target: root.pairing

        // Waits for the Pair() call to return, not for `paired`: BlueZ sets
        // Paired before bonding is done, and a connect that early has its
        // audio profiles refused ("Permission denied"), so the device shows
        // as connected and drops a few seconds later.
        function onPairingChanged(): void {
            if (root.pairing.pairing)
                return;
            if (root.pairing.paired) {
                root.connecting = root.pairing;
                root.pairing.connect();
            } else {
                // Refused, cancelled, timed out.
                root.error = "Could not pair with " + root.pairing.name;
                root.request = null;
            }
            root.pairing = null;
        }
    }

    Connections {
        target: root.connecting

        function onStateChanged(): void {
            const state = root.connecting.state;
            if (state === BluetoothDeviceState.Connecting)
                return;
            if (state === BluetoothDeviceState.Disconnected)
                root.error = "Could not connect to " + root.connecting.name;
            root.connecting = null;
        }
    }

    Process {
        id: agent

        property string buffer: ""

        command: ["bluetoothctl", "--agent", "KeyboardDisplay"]
        running: root.available
        stdinEnabled: true

        onStarted: agent.write("default-agent\n")

        stdout: SplitParser {
            splitMarker: ""
            onRead: data => {
                const text = (agent.buffer + data).replace(/\x1b\[[0-9;]*[A-Za-z]/g, "").slice(-512);
                const match = (pattern, kind) => {
                    const m = text.match(pattern);
                    if (m === null)
                        return false;
                    root.request = {
                        "kind": kind,
                        "value": m[1] ?? ""
                    };
                    return true;
                };
                const done = match(/Confirm passkey (\d+)/, "confirm") || match(/Enter PIN code/, "pin") || match(/Enter passkey/, "passkey") || match(/\bPasskey: (\d+)/, "display") || match(/PIN code: (\S+)/, "display") || match(/Authorize service (\S+)/, "authorize") || match(/Accept pairing/, "authorize");
                if (/Request canceled|Agent released/.test(text))
                    root.request = null;
                agent.buffer = done || /\n/.test(data) ? "" : text;
            }
        }
    }
}
