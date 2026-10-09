// IPv4 address, gateway and DNS of the connection in use, read once when the
// page opens (and again if the connection changes).

import QtQuick
import QtQuick.Layouts
import Quickshell.Io
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    readonly property string device: Network.ethernet.find(e => e.state === "connected")?.device ?? (Network.active !== null ? (Network.wifiDevice?.name ?? "") : "")

    property string address: ""
    property string gateway: ""
    property string dns: ""

    Layout.fillWidth: true
    visible: root.device !== ""
    spacing: Style.spacing.small

    onDeviceChanged: read.running = root.device !== ""
    Component.onCompleted: read.running = root.device !== ""

    SectionHeader {
        text: "Details"
    }

    Repeater {
        model: [
            {
                "name": "IPv4 address",
                "value": root.address
            },
            {
                "name": "Gateway",
                "value": root.gateway
            },
            {
                "name": "DNS",
                "value": root.dns
            }
        ]

        ListItem {
            required property var modelData

            Layout.fillWidth: true
            title: modelData.name
            subtitle: modelData.value || "None"
        }
    }

    Process {
        id: read

        command: ["nmcli", "-t", "-f", "IP4", "device", "show", root.device]
        stdout: StdioCollector {
            onStreamFinished: {
                const values = {
                    "ADDRESS": [],
                    "GATEWAY": [],
                    "DNS": []
                };
                for (const line of this.text.split("\n")) {
                    const split = line.indexOf(":");
                    const key = line.slice(0, split).replace(/^IP4\./, "").replace(/\[\d+\]$/, "");
                    if (key in values && line.slice(split + 1) !== "")
                        values[key].push(line.slice(split + 1));
                }
                root.address = values.ADDRESS.join(", ");
                root.gateway = values.GATEWAY.join(", ");
                root.dns = values.DNS.join(", ");
            }
        }
    }
}
