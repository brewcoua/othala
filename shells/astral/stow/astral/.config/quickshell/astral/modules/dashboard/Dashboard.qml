// The dashboard: the time and a calendar, what is playing, and how hard the
// machine is working: load pills, the last minute of CPU and GPU load, the
// network's throughput, the busiest processes, uptime and load average. Toggles and settings live in the control centre
// (modules/utilities), not here. Hangs from the frame's top edge
// (Drawers.qml); the clock, or hovering that edge, opens it.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell
import Quickshell.Widgets
import qs.services
import qs.components

Item {
    id: root

    property bool shown: false

    implicitWidth: row.implicitWidth + 2 * Theme.padding.large
    implicitHeight: row.implicitHeight + 2 * Theme.padding.large

    Keys.onEscapePressed: Ui.closeAll()

    Binding {
        target: SysStats
        property: "active"
        value: root.shown
    }

    Timer {
        interval: 1000
        running: root.shown && Players.playing
        repeat: true
        onTriggered: Players.tick()
    }

    SystemClock {
        id: clock

        precision: SystemClock.Minutes
    }

    // Bytes per second, short.
    function rate(bytes: real): string {
        if (bytes >= 1048576)
            return (bytes / 1048576).toFixed(1) + " MB/s";
        if (bytes >= 1024)
            return Math.round(bytes / 1024) + " KB/s";
        return Math.round(bytes) + " B/s";
    }

    function since(seconds: real): string {
        const days = Math.floor(seconds / 86400);
        const hours = Math.floor(seconds % 86400 / 3600);
        const minutes = Math.floor(seconds % 3600 / 60);
        return days > 0 ? days + " d " + hours + " h" : (hours > 0 ? hours + " h " + minutes + " min" : minutes + " min");
    }

    component Card: Rectangle {
        color: Theme.layer(1)
        radius: Theme.rounding.normal
    }

    // One resource as a vertical pill, filled from the bottom in proportion
    // to its load, with its load and, where there is a sensor, its
    // temperature under it. The fill turns amber, then red, with the worse
    // of load and heat.
    component Resource: ColumnLayout {
        id: resource

        property real value: 0
        // Degrees Celsius; 0 for none.
        property real temp: 0
        property string name: ""

        // Heat counts from 50 °C, and 90 °C is as bad as full load.
        readonly property real strain: Math.max(resource.value, resource.temp > 0 ? (resource.temp - 50) / 40 : 0)
        readonly property color tint: resource.strain < 0.6 ? Theme.c.primary : (resource.strain < 0.85 ? Theme.c.warning : Theme.c.error)

        spacing: Theme.spacing.small / 2

        // Clips the fill, so a low load is a thin sliver rather than a
        // fill held to the track's rounded end.
        ClippingRectangle {
            id: track

            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: Theme.spacing.small / 2
            implicitWidth: Theme.iconSize + 2 * Theme.padding.normal
            implicitHeight: Math.round(Theme.fontSize * 4)
            radius: Theme.rounding.small
            color: Theme.layer(3)

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: track.height * Math.max(0, Math.min(1, resource.value))
                color: resource.tint

                Behavior on height {
                    Anim {}
                }

                Behavior on color {
                    CAnim {}
                }
            }
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            text: resource.name
            font.pixelSize: Theme.fontSizes.small
            color: Theme.c.on_surface_dim
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            text: Math.round(resource.value * 100) + "%"
            font.bold: true
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            // Holds its line when there is no sensor, so the pills line up.
            opacity: resource.temp > 0 ? 1 : 0
            text: Math.round(resource.temp) + "°"
            font.pixelSize: Theme.fontSizes.small
            color: resource.strain >= 0.6 ? resource.tint : Theme.c.on_surface_dim
        }
    }

    // A line over the last minute, scaled to `max`, newest at the right
    // edge. Two series are two Graphs on top of each other.
    component Graph: Shape {
        id: graph

        property var values: []
        property real max: 1
        property color color: Theme.c.primary

        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: graph.color
            strokeWidth: 2
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin

            PathPolyline {
                path: graph.values.map((v, i) => Qt.point(graph.width * (1 - (graph.values.length - 1 - i) / (SysStats.historyLength - 1)), graph.height * (1 - Math.min(1, v / Math.max(graph.max, 1e-9)))))
            }
        }
    }

    RowLayout {
        id: row

        anchors.centerIn: parent
        spacing: Theme.spacing.normal

        // Time, date and the month.
        Card {
            Layout.fillHeight: true
            implicitWidth: when.implicitWidth + 2 * Theme.padding.large
            implicitHeight: when.implicitHeight + 2 * Theme.padding.large

            ColumnLayout {
                id: when

                anchors.centerIn: parent
                spacing: Theme.spacing.small

                StyledText {
                    text: Qt.formatDateTime(clock.date, "HH:mm")
                    font.pixelSize: Theme.fontSizes.extraLarge
                    font.bold: true
                    color: Theme.c.primary
                }

                StyledText {
                    text: Qt.formatDateTime(clock.date, "dddd d MMMM")
                    color: Theme.c.on_surface_dim
                }

                DayOfWeekRow {
                    Layout.fillWidth: true
                    delegate: StyledText {
                        required property string shortName

                        text: shortName.slice(0, 2)
                        horizontalAlignment: Text.AlignHCenter
                        font.pixelSize: Theme.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }
                }

                MonthGrid {
                    id: grid

                    Layout.fillWidth: true
                    month: clock.date.getMonth()
                    year: clock.date.getFullYear()

                    delegate: Rectangle {
                        required property var model

                        readonly property bool today: model.today

                        implicitWidth: Theme.iconSize + Theme.padding.small * 2
                        implicitHeight: implicitWidth
                        radius: height / 2
                        color: today ? Theme.c.primary : "transparent"

                        StyledText {
                            anchors.centerIn: parent
                            text: parent.model.day
                            font.pixelSize: Theme.fontSizes.small
                            color: parent.today ? Theme.c.on_primary : (parent.model.month === grid.month ? Theme.c.on_surface : Theme.c.on_surface_dim)
                            opacity: parent.model.month === grid.month ? 1 : 0.5
                        }
                    }
                }
            }
        }

        // What is playing.
        Card {
            Layout.fillHeight: true
            implicitWidth: Math.round(Theme.fontSize * 18)

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.padding.large
                spacing: Theme.spacing.small

                ClippingRectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Theme.rounding.small
                    color: Theme.layer(2)

                    Image {
                        anchors.fill: parent
                        source: Players.art
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        visible: Players.art !== ""
                    }

                    Glyph {
                        anchors.centerIn: parent
                        visible: Players.art === ""
                        text: Icons.music
                        font.pixelSize: Theme.iconSize * 2
                        color: Theme.c.on_surface_dim
                    }
                }

                StyledText {
                    Layout.fillWidth: true
                    text: Players.has ? (Players.title || Players.active.identity) : "Nothing playing"
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: Players.artist !== ""
                    text: Players.artist
                    color: Theme.c.on_surface_dim
                    horizontalAlignment: Text.AlignHCenter
                }

                Rectangle {
                    Layout.fillWidth: true
                    visible: Players.length > 0
                    implicitHeight: 4
                    radius: 2
                    color: Theme.layer(3)

                    Rectangle {
                        width: parent.width * Math.min(1, Players.position / Math.max(1, Players.length))
                        height: parent.height
                        radius: parent.radius
                        color: Theme.c.primary
                    }
                }

                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: Theme.spacing.small
                    enabled: Players.has

                    IconButton {
                        icon: Icons.previous
                        onClicked: Players.previous()
                    }

                    IconButton {
                        icon: Players.playing ? Icons.pause : Icons.play
                        filled: true
                        size: Theme.iconSize + 2 * Theme.padding.normal
                        onClicked: Players.playPause()
                    }

                    IconButton {
                        icon: Icons.next
                        onClicked: Players.next()
                    }
                }
            }
        }

        // How hard the machine is working.
        Card {
            Layout.fillHeight: true
            // As wide as the pills: the text below elides rather than
            // widening the card to the longest process name.
            implicitWidth: pills.implicitWidth + 2 * Theme.padding.large
            implicitHeight: resources.implicitHeight + 2 * Theme.padding.large

            ColumnLayout {
                id: resources

                anchors.fill: parent
                anchors.margins: Theme.padding.large
                spacing: Theme.spacing.normal

                RowLayout {
                    id: pills

                    Layout.alignment: Qt.AlignHCenter
                    spacing: Theme.spacing.normal

                    Resource {
                        value: SysStats.cpu
                        temp: SysStats.cpuTemp
                        name: "CPU"
                    }

                    Resource {
                        value: SysStats.memory
                        name: "RAM"
                    }

                    Resource {
                        visible: SysStats.hasGpu
                        value: SysStats.gpu
                        temp: SysStats.gpuTemp
                        name: "GPU"
                    }

                    Resource {
                        value: SysStats.disk
                        name: "Disk"
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: Math.round(Theme.fontSize * 3)
                    radius: Theme.rounding.small
                    color: Theme.layer(2)

                    Graph {
                        anchors.fill: parent
                        anchors.margins: Theme.padding.normal
                        values: SysStats.cpuHistory
                    }

                    Graph {
                        anchors.fill: parent
                        anchors.margins: Theme.padding.normal
                        values: SysStats.gpuHistory
                        color: Theme.c.accent
                    }

                    RowLayout {
                        anchors.top: parent.top
                        anchors.right: parent.right
                        anchors.margins: Theme.padding.small
                        spacing: Theme.spacing.small

                        StyledText {
                            text: "CPU"
                            font.pixelSize: Theme.fontSizes.small
                            color: Theme.c.primary
                        }

                        StyledText {
                            visible: SysStats.hasGpu
                            text: "GPU"
                            font.pixelSize: Theme.fontSizes.small
                            color: Theme.c.accent
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacing.small

                    Glyph {
                        text: Icons.download
                        color: Theme.c.primary
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: root.rate(SysStats.netDown)
                        font.pixelSize: Theme.fontSizes.small
                    }

                    Glyph {
                        text: Icons.upload
                        color: Theme.c.accent
                    }

                    StyledText {
                        Layout.fillWidth: true
                        text: root.rate(SysStats.netUp)
                        font.pixelSize: Theme.fontSizes.small
                    }
                }

                Item {
                    id: traffic

                    readonly property real max: Math.max(...SysStats.downHistory, ...SysStats.upHistory)

                    Layout.fillWidth: true
                    Layout.preferredHeight: Theme.iconSize

                    Graph {
                        anchors.fill: parent
                        values: SysStats.downHistory
                        max: traffic.max
                    }

                    Graph {
                        anchors.fill: parent
                        values: SysStats.upHistory
                        max: traffic.max
                        color: Theme.c.accent
                    }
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
                            text: Math.round(modelData.cpu) + "%"
                            font.pixelSize: Theme.fontSizes.small
                            color: Theme.c.on_surface_dim
                        }
                    }
                }

                StyledText {
                    Layout.fillWidth: true
                    text: "up " + root.since(SysStats.uptime) + " · load " + SysStats.load.map(l => l.toFixed(2)).join(" ")
                    font.pixelSize: Theme.fontSizes.small
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                }
            }
        }
    }
}
