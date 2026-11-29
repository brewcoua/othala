// How hard the machine is working, after caelestia's three gauges: GPU, CPU
// and memory with storage, each ring split into two arcs. Under them, the
// network with the last minute of traffic, and the busiest processes.
//
// The gauges set the width. The two halves under them take what the gauges
// give and hold a fixed height, so neither a long process name nor a burst
// of traffic resizes the panel.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import qs.lib.services
import qs.services
import qs.lib.components

ColumnLayout {
    id: root

    readonly property real gauge: Math.round(Theme.fontSize * 12)
    readonly property int rows: 5

    spacing: Style.spacing.normal

    // Bytes, short.
    function bytes(n: real): string {
        const units = ["B", "KB", "MB", "GB", "TB"];
        let i = 0;
        while (n >= 1024 && i < units.length - 1) {
            n /= 1024;
            i++;
        }
        return (i >= 2 ? n.toFixed(1) : Math.round(n)) + " " + units[i];
    }

    // One arc of a Gauge, clockwise from `from` degrees (0 is three o'clock).
    component Arc: ShapePath {
        id: arc

        required property Item gauge
        property real from: 0
        property real sweep: 0

        strokeWidth: arc.gauge.thickness
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap

        PathAngleArc {
            centerX: arc.gauge.width / 2
            centerY: arc.gauge.height / 2
            radiusX: arc.gauge.radius
            radiusY: arc.gauge.radius
            startAngle: arc.from
            sweepAngle: arc.sweep
        }
    }

    // A process's name, CPU and memory, in fixed columns.
    component ProcessRow: RowLayout {
        property string name: ""
        property string cpu: ""
        property string memory: ""
        property color colour: Theme.c.on_surface

        Layout.fillWidth: true
        Layout.preferredHeight: Style.iconSize
        spacing: Style.spacing.small

        StyledText {
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            text: parent.name
            color: parent.colour
            elide: Text.ElideRight
        }

        StyledText {
            Layout.preferredWidth: Theme.fontSize * 4
            text: parent.cpu
            color: parent.colour
            horizontalAlignment: Text.AlignRight
        }

        StyledText {
            Layout.preferredWidth: Theme.fontSize * 4
            text: parent.memory
            color: parent.colour
            horizontalAlignment: Text.AlignRight
        }
    }

    // A ring in two arcs: the long one, from the lower right round to the
    // upper left, with its value in the middle; the short one across the top,
    // with its value beside the gap.
    component Gauge: Item {
        id: gauge

        property real value1: 0
        property real value2: 0
        property string label1: ""
        property string label2: ""
        property string sublabel1: ""
        property string sublabel2: ""
        property bool primary: false

        readonly property real scale: gauge.primary ? 1.2 : 1
        readonly property real thickness: Math.round(Theme.fontSize * 0.75 * gauge.scale)
        readonly property real radius: (gauge.width - gauge.thickness) / 2
        property real shown1: Math.max(0, Math.min(1, gauge.value1))
        property real shown2: Math.max(0, Math.min(1, gauge.value2))

        Behavior on shown1 {
            Anim {}
        }

        Behavior on shown2 {
            Anim {}
        }

        implicitWidth: Math.round(root.gauge * gauge.scale)
        implicitHeight: implicitWidth

        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer

            Arc {
                gauge: gauge
                from: 45
                sweep: 175
                strokeColor: Theme.layer(3)
            }

            Arc {
                gauge: gauge
                from: 45
                sweep: 175 * gauge.shown1
                strokeColor: Theme.c.primary
            }

            Arc {
                gauge: gauge
                from: 230
                sweep: 130
                strokeColor: Theme.layer(3)
            }

            Arc {
                gauge: gauge
                from: 230
                sweep: 130 * gauge.shown2
                strokeColor: Theme.c.secondary
            }
        }

        Column {
            anchors.centerIn: parent

            StyledText {
                anchors.horizontalCenter: parent.horizontalCenter
                text: gauge.label1
                font.pixelSize: Math.round(Style.fontSizes.extraLarge * gauge.scale)
                font.bold: true
            }

            StyledText {
                anchors.horizontalCenter: parent.horizontalCenter
                text: gauge.sublabel1
                font.pixelSize: Math.round(Style.fontSizes.smaller * gauge.scale)
                color: Theme.c.on_surface_dim
            }
        }

        Column {
            anchors.horizontalCenter: parent.right
            anchors.horizontalCenterOffset: -gauge.thickness / 2
            anchors.top: parent.verticalCenter
            anchors.topMargin: gauge.thickness / 2 + Style.spacing.small

            StyledText {
                anchors.horizontalCenter: parent.horizontalCenter
                text: gauge.label2
                font.pixelSize: Math.round(Style.fontSizes.smaller * gauge.scale)
                font.bold: true
            }

            StyledText {
                anchors.horizontalCenter: parent.horizontalCenter
                text: gauge.sublabel2
                font.pixelSize: Math.round(Style.fontSizes.small * gauge.scale)
                color: Theme.c.on_surface_dim
            }
        }
    }

    RowLayout {
        id: gauges

        Layout.alignment: Qt.AlignHCenter
        Layout.margins: Style.padding.large
        Layout.rightMargin: Style.padding.large * 2.5
        spacing: Style.spacing.larger * 3

        Gauge {
            visible: SysStats.hasGpu
            value1: SysStats.gpuTemp / 90
            value2: SysStats.gpu
            label1: Math.round(SysStats.gpuTemp) + "°C"
            label2: Math.round(SysStats.gpu * 100) + "%"
            sublabel1: "GPU temp"
            sublabel2: "Usage"
        }

        Gauge {
            primary: true
            value1: SysStats.cpuTemp / 90
            value2: SysStats.cpu
            label1: Math.round(SysStats.cpuTemp) + "°C"
            label2: Math.round(SysStats.cpu * 100) + "%"
            sublabel1: "CPU temp"
            sublabel2: "Usage"
        }

        Gauge {
            value1: SysStats.memory
            value2: SysStats.disk
            label1: root.bytes(SysStats.memoryUsed)
            label2: root.bytes(SysStats.diskUsed)
            sublabel1: "Memory"
            sublabel2: "Storage"
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Style.spacing.normal

        // The network: what it is, how fast now, how much since boot, and
        // the last minute, down filled and up as a line on one scale. The
        // scale is a square root, so one burst does not flatten the rest.
        Card {
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            implicitHeight: net.implicitHeight + 2 * Style.padding.large

            ColumnLayout {
                id: net

                anchors.fill: parent
                anchors.margins: Style.padding.large
                spacing: Style.spacing.small

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Style.spacing.small

                    Glyph {
                        text: Network.wired ? Icons.wired : (Network.active !== null ? Icons.signal(Network.active.signal) : Icons.wifiOff)
                        color: Theme.c.primary
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: Network.wired ? "Wired" : (Network.active?.ssid ?? "Offline")
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    // The graph's key.
                    Repeater {
                        model: [["Down", Theme.c.primary], ["Up", Theme.c.secondary]]

                        RowLayout {
                            required property var modelData

                            spacing: Style.spacing.small / 2

                            Rectangle {
                                implicitWidth: Math.round(Theme.fontSize * 0.9)
                                implicitHeight: 2
                                color: parent.modelData[1]
                            }

                            StyledText {
                                text: parent.modelData[0]
                                font.pixelSize: Style.fontSizes.small
                                color: Theme.c.on_surface_dim
                            }
                        }
                    }
                }

                Item {
                    id: traffic

                    readonly property real max: Math.sqrt(Math.max(1024, ...SysStats.downHistory, ...SysStats.upHistory)) * 1.1

                    function points(values: var): var {
                        const step = traffic.width / (SysStats.historyLength - 1);
                        const start = traffic.width - (values.length - 1) * step;
                        return values.map((v, i) => Qt.point(start + i * step, traffic.height * (1 - Math.sqrt(v) / traffic.max)));
                    }

                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.round(Theme.fontSize * 5.5)

                    Rectangle {
                        anchors.fill: parent
                        radius: Style.rounding.small
                        color: Theme.layer(2)
                    }

                    // Rates to read the graph by, on its scale: the highest
                    // three that fit under the top.
                    Repeater {
                        model: [[1 << 10, "1 KB/s"], [10 << 10, "10 KB/s"], [100 << 10, "100 KB/s"], [1 << 20, "1 MB/s"], [10 << 20, "10 MB/s"], [100 << 20, "100 MB/s"], [1 << 30, "1 GB/s"]].filter(l => Math.sqrt(l[0]) / traffic.max < 0.85).slice(-3)

                        Item {
                            required property var modelData

                            width: traffic.width
                            y: Math.round(traffic.height * (1 - Math.sqrt(modelData[0]) / traffic.max))

                            Rectangle {
                                width: parent.width
                                height: 1
                                color: Theme.c.border
                            }

                            StyledText {
                                anchors.left: parent.left
                                anchors.leftMargin: Style.padding.small
                                anchors.bottom: parent.top
                                text: parent.modelData[1]
                                font.pixelSize: Style.fontSizes.small
                                color: Theme.c.on_surface_dim
                            }
                        }
                    }

                    Shape {
                        anchors.fill: parent
                        visible: SysStats.downHistory.length > 1
                        preferredRendererType: Shape.CurveRenderer

                        ShapePath {
                            strokeColor: Theme.c.primary
                            strokeWidth: 2
                            fillColor: Theme.fade(Theme.c.primary, 0.2)
                            joinStyle: ShapePath.RoundJoin

                            PathPolyline {
                                path: {
                                    const p = traffic.points(SysStats.downHistory);
                                    return p.length > 1 ? [Qt.point(p[0].x, traffic.height)].concat(p, [Qt.point(traffic.width, traffic.height)]) : [];
                                }
                            }
                        }

                        ShapePath {
                            strokeColor: Theme.c.secondary
                            strokeWidth: 2
                            fillColor: "transparent"
                            joinStyle: ShapePath.RoundJoin
                            capStyle: ShapePath.RoundCap

                            PathPolyline {
                                path: traffic.points(SysStats.upHistory)
                            }
                        }
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 3
                    rowSpacing: 0
                    columnSpacing: Style.spacing.small

                    Glyph {
                        text: Icons.download
                        color: Theme.c.primary
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: root.bytes(SysStats.netDown) + "/s"
                    }

                    StyledText {
                        text: root.bytes(SysStats.netReceived)
                        color: Theme.c.on_surface_dim
                    }

                    Glyph {
                        text: Icons.upload
                        color: Theme.c.secondary
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: root.bytes(SysStats.netUp) + "/s"
                    }

                    StyledText {
                        text: root.bytes(SysStats.netSent)
                        color: Theme.c.on_surface_dim
                    }
                }
            }
        }

        // The busiest processes, always `rows` lines tall.
        Card {
            Layout.fillWidth: true
            Layout.preferredWidth: 1
            Layout.fillHeight: true
            implicitHeight: procs.implicitHeight + 2 * Style.padding.large

            ColumnLayout {
                id: procs

                anchors.fill: parent
                anchors.margins: Style.padding.large
                spacing: Style.spacing.small / 2

                ProcessRow {
                    name: "Process"
                    cpu: "CPU"
                    memory: "Mem"
                    colour: Theme.c.on_surface_dim
                }

                Repeater {
                    model: root.rows

                    ProcessRow {
                        required property int index

                        readonly property var process: SysStats.processes[index] ?? null

                        name: process?.name ?? ""
                        cpu: process ? process.cpu.toFixed(1) + "%" : ""
                        memory: process ? process.memory.toFixed(1) + "%" : ""
                    }
                }

                StyledText {
                    Layout.fillWidth: true
                    text: "load " + SysStats.load.map(l => l.toFixed(2)).join("  ")
                    font.pixelSize: Style.fontSizes.small
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                }
            }
        }
    }
}
