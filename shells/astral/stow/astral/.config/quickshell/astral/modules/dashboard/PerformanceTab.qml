// How hard the machine is working: CPU and GPU with their temperatures and
// last minute, memory, the root disk, the network, and the busiest
// processes.

import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components

GridLayout {
    id: root

    columns: 3
    rowSpacing: Theme.spacing.normal
    columnSpacing: Theme.spacing.normal

    // Bytes, short.
    function bytes(n: real): string {
        const units = ["B", "KB", "MB", "GB", "TB"];
        let i = 0;
        while (n >= 1024 && i < units.length - 1) {
            n /= 1024;
            i++;
        }
        return (i >= 3 ? n.toFixed(1) : Math.round(n)) + " " + units[i];
    }

    // A processor: its load as a ring, its name and temperature, and the
    // last minute of load.
    component Hero: Card {
        id: hero

        property string icon: ""
        property string name: ""
        property real value: 0
        property real temp: 0
        property var history: []

        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: Math.round(Theme.fontSize * 24)
        implicitHeight: heroRow.implicitHeight + 2 * Theme.padding.large

        RowLayout {
            id: heroRow

            anchors.fill: parent
            anchors.margins: Theme.padding.large
            spacing: Theme.spacing.larger

            Ring {
                id: ring

                value: hero.value
                temp: hero.temp

                StyledText {
                    anchors.centerIn: parent
                    text: Math.round(hero.value * 100) + "%"
                    font.pixelSize: Theme.fontSizes.larger
                    font.bold: true
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Theme.spacing.small / 2

                RowLayout {
                    spacing: Theme.spacing.small

                    Glyph {
                        text: hero.icon
                        color: Theme.c.primary
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: hero.name
                        font.bold: true
                        elide: Text.ElideRight
                    }
                }

                RowLayout {
                    visible: hero.temp > 0
                    spacing: Theme.spacing.small

                    Glyph {
                        text: Icons.temperature
                        color: ring.strain >= 0.6 ? ring.tint : Theme.c.on_surface_dim
                    }

                    StyledText {
                        text: Math.round(hero.temp) + " °C"
                        color: ring.strain >= 0.6 ? ring.tint : Theme.c.on_surface_dim
                    }
                }

                Graph {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: Math.round(Theme.fontSize * 2.5)
                    values: hero.history
                    color: ring.tint
                }
            }
        }
    }

    // Used of total, as a ring.
    component Usage: Card {
        id: usage

        property string icon: ""
        property string name: ""
        property real used: 0
        property real total: 0

        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: usageRow.implicitWidth + 2 * Theme.padding.large
        implicitHeight: usageRow.implicitHeight + 2 * Theme.padding.large

        RowLayout {
            id: usageRow

            anchors.fill: parent
            anchors.margins: Theme.padding.large
            spacing: Theme.spacing.larger

            Ring {
                value: usage.total > 0 ? usage.used / usage.total : 0

                Glyph {
                    anchors.centerIn: parent
                    text: usage.icon
                    font.pixelSize: Theme.iconSize * 1.3
                    color: Theme.c.on_surface_dim
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spacing.small / 2

                StyledText {
                    text: usage.name
                    font.bold: true
                }

                StyledText {
                    text: Math.round(usage.total > 0 ? usage.used / usage.total * 100 : 0) + "%"
                    font.pixelSize: Theme.fontSizes.large
                    color: Theme.c.primary
                }

                StyledText {
                    text: root.bytes(usage.used) + " / " + root.bytes(usage.total)
                    color: Theme.c.on_surface_dim
                }
            }
        }
    }

    Hero {
        icon: Icons.cpu
        name: SysStats.cpuName || "CPU"
        value: SysStats.cpu
        temp: SysStats.cpuTemp
        history: SysStats.cpuHistory
    }

    Hero {
        visible: SysStats.hasGpu
        icon: Icons.gpu
        name: SysStats.gpuName || "GPU"
        value: SysStats.gpu
        temp: SysStats.gpuTemp
        history: SysStats.gpuHistory
    }

    Usage {
        icon: Icons.ram
        name: "Memory"
        used: SysStats.memoryUsed
        total: SysStats.memoryTotal
    }

    // Down and up over the last minute, on one scale.
    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitHeight: net.implicitHeight + 2 * Theme.padding.large

        ColumnLayout {
            id: net

            anchors.fill: parent
            anchors.margins: Theme.padding.large
            spacing: Theme.spacing.small

            RowLayout {
                spacing: Theme.spacing.small

                Glyph {
                    text: Icons.download
                    color: Theme.c.primary
                }

                StyledText {
                    Layout.fillWidth: true
                    text: root.bytes(SysStats.netDown) + "/s"
                }

                Glyph {
                    text: Icons.upload
                    color: Theme.c.tertiary
                }

                StyledText {
                    Layout.fillWidth: true
                    text: root.bytes(SysStats.netUp) + "/s"
                }
            }

            Item {
                id: traffic

                readonly property real max: Math.max(1024, ...SysStats.downHistory, ...SysStats.upHistory)

                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: Math.round(Theme.fontSize * 3)

                Graph {
                    anchors.fill: parent
                    values: SysStats.downHistory
                    max: traffic.max
                }

                Graph {
                    anchors.fill: parent
                    values: SysStats.upHistory
                    max: traffic.max
                    color: Theme.c.tertiary
                }
            }
        }
    }

    Usage {
        icon: Icons.storage
        name: "Disk  /"
        used: SysStats.diskUsed
        total: SysStats.diskTotal
    }

    // The busiest processes, by CPU over the last half second.
    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitHeight: procs.implicitHeight + 2 * Theme.padding.large

        ColumnLayout {
            id: procs

            anchors.fill: parent
            anchors.margins: Theme.padding.large
            spacing: Theme.spacing.small / 2

            StyledText {
                text: "Processes"
                font.bold: true
            }

            Repeater {
                model: SysStats.processes

                RowLayout {
                    required property var modelData

                    Layout.fillWidth: true
                    spacing: Theme.spacing.small

                    StyledText {
                        Layout.fillWidth: true
                        text: modelData.name
                        elide: Text.ElideRight
                        font.pixelSize: Theme.fontSizes.small
                    }

                    StyledText {
                        text: modelData.cpu.toFixed(1) + "%"
                        font.pixelSize: Theme.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            StyledText {
                Layout.fillWidth: true
                text: "load " + SysStats.load.map(l => l.toFixed(2)).join(" ")
                font.pixelSize: Theme.fontSizes.small
                color: Theme.c.on_surface_dim
            }
        }
    }
}
