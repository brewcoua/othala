pragma Singleton

// NetworkManager: Wi-Fi and wired devices through Quickshell's own D-Bus
// client, VPN profiles through nmcli, which the client does not see.
//
// `nmcli monitor` prints a line whenever anything changes, and every line
// triggers one re-read of the VPN list. Connecting to a hidden network also
// goes through nmcli, as the client can only connect to what a scan found.
//
// Wi-Fi scans only while something looks at it: a view adds itself to
// `viewers` while it is open (`Component.onCompleted: Network.viewers++`,
// `Component.onDestruction: Network.viewers--`).

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Networking

Singleton {
    id: root

    readonly property bool wifiEnabled: Networking.wifiEnabled
    readonly property var wifiDevice: Networking.devices.values.find(d => d.type === DeviceType.Wifi) ?? null
    // [{ device, state, connection }], wired devices only.
    readonly property var ethernet: Networking.devices.values.filter(d => d.type === DeviceType.Wired).map(d => ({
                "device": d.name,
                "state": ConnectionState.toString(d.state).toLowerCase(),
                "connection": d.network?.name ?? ""
            }))
    readonly property bool wired: root.ethernet.some(e => e.state === "connected")
    // [{ name, uuid, active }]: NetworkManager VPN and WireGuard profiles.
    property var vpns: []
    readonly property bool vpnActive: root.vpns.some(v => v.active)
    // [{ ssid, signal, secure, active, known, changing }]: connected first,
    // then known, then strongest. `signal` is a percentage.
    readonly property var networks: (root.wifiDevice?.networks.values ?? []).map(n => ({
                "ssid": n.name,
                "signal": Math.round(n.signalStrength * 100),
                "secure": n.security !== WifiSecurityType.Open,
                "active": n.connected,
                "known": n.known,
                "changing": n.stateChanging
            })).sort((a, b) => b.active - a.active || b.known - a.known || b.signal - a.signal)
    readonly property var active: root.networks.find(n => n.active) ?? null
    readonly property bool scanning: root.wifiDevice?.scannerEnabled ?? false
    // The SSID, device or profile an action is bringing up or down, so its
    // row can say so until it returns.
    readonly property string busy: root.running !== "" ? root.running : (root.networks.find(n => n.changing)?.ssid ?? "")
    property string error: ""

    property int viewers: 0
    property string running: ""

    function setWifi(on: bool): void {
        Networking.wifiEnabled = on;
    }

    // Scans for a while even with no view open, for a caller that cannot
    // count itself in `viewers`.
    function rescan(): void {
        burst.restart();
    }

    function find(ssid: string): var {
        return root.wifiDevice?.networks.values.find(n => n.name === ssid) ?? null;
    }

    function connect(ssid: string, password: string): void {
        const network = root.find(ssid);
        if (network === null)
            return;
        root.error = "";
        if (password === "")
            network.connect();
        else
            network.connectWithPsk(password);
    }

    function connectHidden(ssid: string, password: string): void {
        const args = ["nmcli", "device", "wifi", "connect", ssid];
        root.run(password === "" ? args.concat(["hidden", "yes"]) : args.concat(["password", password, "hidden", "yes"]), ssid);
    }

    function disconnect(): void {
        root.wifiDevice?.disconnect();
    }

    function forget(ssid: string): void {
        root.find(ssid)?.forget();
    }

    function setDevice(device: string, on: bool): void {
        const wired = Networking.devices.values.find(d => d.name === device);
        if (!on && wired)
            wired.disconnect();
        else
            root.run(["nmcli", "device", "connect", device], device);
    }

    function setVpn(vpn: var, on: bool): void {
        root.run(["nmcli", "connection", on ? "up" : "down", "uuid", vpn.uuid], vpn.name);
    }

    function run(command: var, busy: string): void {
        root.error = "";
        root.running = busy;
        action.command = command;
        action.running = true;
    }

    function failure(reason: int): string {
        switch (reason) {
        case ConnectionFailReason.NoSecrets:
            return "Wrong or missing password";
        case ConnectionFailReason.WifiAuthTimeout:
            return "Authentication timed out";
        case ConnectionFailReason.WifiNetworkLost:
            return "Network out of range";
        case ConnectionFailReason.WifiClientDisconnected:
            return "Disconnected by the access point";
        default:
            return "Could not connect";
        }
    }

    // nmcli -t separates fields with ':' and escapes literal ones as '\:'.
    function fields(line: string): var {
        return line.replace(/\\:/g, "\u0000").split(":").map(f => f.replace(/\u0000/g, ":"));
    }

    Component.onCompleted: profiles.running = true

    Binding {
        target: root.wifiDevice
        property: "scannerEnabled"
        value: root.wifiEnabled && (root.viewers > 0 || burst.running)
        when: root.wifiDevice !== null
    }

    Timer {
        id: burst

        interval: 10000
    }

    Instantiator {
        model: root.wifiDevice?.networks ?? null

        delegate: Connections {
            required property var modelData

            target: modelData

            function onConnectionFailed(reason: int): void {
                root.error = root.failure(reason);
            }
        }
    }

    Process {
        command: ["nmcli", "monitor"]
        running: true
        stdout: SplitParser {
            onRead: debounce.restart()
        }
    }

    // A connection attempt prints a burst of lines; read once at the end.
    Timer {
        id: debounce

        interval: 300
        onTriggered: profiles.running = true
    }

    Process {
        id: profiles

        command: ["nmcli", "-t", "-f", "NAME,UUID,TYPE,ACTIVE", "connection", "show"]
        stdout: StdioCollector {
            onStreamFinished: root.vpns = this.text.split("\n").map(root.fields).filter(f => f[2] === "vpn" || f[2] === "wireguard").map(([name, uuid, type, active]) => ({
                        "name": name,
                        "uuid": uuid,
                        "active": active === "yes"
                    }))
        }
    }

    Process {
        id: action

        stderr: StdioCollector {
            id: actionErrors
        }
        onExited: code => {
            root.error = code === 0 ? "" : actionErrors.text.trim().replace(/^Error: /, "");
            root.running = "";
            profiles.running = true;
        }
    }
}
