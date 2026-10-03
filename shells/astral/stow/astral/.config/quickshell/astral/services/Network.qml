pragma Singleton

// NetworkManager, through nmcli.
//
// `nmcli monitor` prints a line whenever anything changes, and every line
// triggers one re-read of the device and wifi lists; that is cheaper and
// simpler than tracking NetworkManager's D-Bus objects. Connecting to a
// secured network nmcli has no profile for needs its password, which the
// caller passes in.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool wifiEnabled: false
    property bool wired: false
    // [{ ssid, signal, secure, active }], strongest first, one per SSID.
    property var networks: []
    readonly property var active: root.networks.find(n => n.active) ?? null
    property string error: ""

    function setWifi(on: bool): void {
        root.run(["nmcli", "radio", "wifi", on ? "on" : "off"]);
    }

    function rescan(): void {
        root.run(["nmcli", "device", "wifi", "rescan"]);
    }

    function connect(ssid: string, password: string): void {
        const args = ["nmcli", "device", "wifi", "connect", ssid];
        root.run(password === "" ? args : args.concat(["password", password]));
    }

    function disconnect(): void {
        if (root.active !== null)
            root.run(["nmcli", "connection", "down", "id", root.active.ssid]);
    }

    function run(command: var): void {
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

        command: ["nmcli", "-t", "-f", "TYPE,STATE", "device"]
        stdout: StdioCollector {
            onStreamFinished: root.wired = this.text.split("\n").some(l => l === "ethernet:connected")
        }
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
            root.refresh();
        }
    }
}
