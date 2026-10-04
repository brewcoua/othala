pragma Singleton

// NetworkManager, through nmcli: wired devices, VPN profiles and Wi-Fi.
//
// `nmcli monitor` prints a line whenever anything changes, and every line
// triggers one re-read of the lists; that is cheaper and simpler than
// tracking NetworkManager's D-Bus objects, and unlike Quickshell.Networking
// it sees VPNs. Connecting to a secured network nmcli has no profile for
// needs its password, which the caller passes in.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool wifiEnabled: false
    // [{ device, state, connection }], ethernet only.
    property var ethernet: []
    readonly property bool wired: root.ethernet.some(e => e.state === "connected")
    // [{ name, uuid, active }]: NetworkManager VPN and WireGuard profiles.
    property var vpns: []
    readonly property bool vpnActive: root.vpns.some(v => v.active)
    // [{ ssid, signal, secure, active }], strongest first, one per SSID.
    property var networks: []
    readonly property var active: root.networks.find(n => n.active) ?? null
    readonly property bool scanning: scan.running
    // The SSID, device or profile an action is bringing up or down, so its
    // row can say so until nmcli returns.
    property string busy: ""
    property string error: ""

    function setWifi(on: bool): void {
        root.run(["nmcli", "radio", "wifi", on ? "on" : "off"], "");
    }

    function rescan(): void {
        scan.running = true;
    }

    function connect(ssid: string, password: string): void {
        const args = ["nmcli", "device", "wifi", "connect", ssid];
        root.run(password === "" ? args : args.concat(["password", password]), ssid);
    }

    function disconnect(): void {
        if (root.active !== null)
            root.run(["nmcli", "connection", "down", "id", root.active.ssid], root.active.ssid);
    }

    function setDevice(device: string, on: bool): void {
        root.run(["nmcli", "device", on ? "connect" : "disconnect", device], device);
    }

    function setVpn(vpn: var, on: bool): void {
        root.run(["nmcli", "connection", on ? "up" : "down", "uuid", vpn.uuid], vpn.name);
    }

    function run(command: var, busy: string): void {
        root.busy = busy;
        action.command = command;
        action.running = true;
    }

    // nmcli -t separates fields with ':' and escapes literal ones as '\:'.
    function fields(line: string): var {
        return line.replace(/\\:/g, "\u0000").split(":").map(f => f.replace(/\u0000/g, ":"));
    }

    function refresh(): void {
        radio.running = true;
        devices.running = true;
        profiles.running = true;
        wifi.running = true;
    }

    Component.onCompleted: root.refresh()

    Process {
        id: monitor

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
        onTriggered: root.refresh()
    }

    Process {
        id: radio

        command: ["nmcli", "radio", "wifi"]
        stdout: StdioCollector {
            onStreamFinished: root.wifiEnabled = this.text.trim() === "enabled"
        }
    }

    Process {
        id: devices

        command: ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]
        stdout: StdioCollector {
            onStreamFinished: root.ethernet = this.text.split("\n").map(root.fields).filter(f => f[1] === "ethernet").map(([device, type, state, connection]) => ({
                        "device": device,
                        "state": state,
                        "connection": connection
                    }))
        }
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
        id: scan

        command: ["nmcli", "device", "wifi", "rescan"]
        onExited: root.refresh()
    }

    Process {
        id: wifi

        command: ["nmcli", "-t", "-f", "ACTIVE,SIGNAL,SECURITY,SSID", "device", "wifi", "list", "--rescan", "no"]
        stdout: StdioCollector {
            onStreamFinished: {
                const seen = {};
                for (const line of this.text.split("\n")) {
                    const [active, signal, security, ssid] = root.fields(line);
                    if (!ssid)
                        continue;
                    const n = {
                        "ssid": ssid,
                        "signal": Number(signal),
                        "secure": security !== "",
                        "active": active === "yes"
                    };
                    const prev = seen[ssid];
                    if (!prev || n.active || (!prev.active && n.signal > prev.signal))
                        seen[ssid] = n;
                }
                root.networks = Object.values(seen).sort((a, b) => b.active - a.active || b.signal - a.signal);
            }
        }
    }

    Process {
        id: action

        stderr: StdioCollector {
            id: actionErrors
        }
        onExited: code => {
            root.error = code === 0 ? "" : actionErrors.text.trim().replace(/^Error: /, "");
            root.busy = "";
            root.refresh();
        }
    }
}
