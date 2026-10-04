// The dashboard: the time and a calendar, what is playing, and how hard the
// machine is working. Toggles and settings live in the control centre
// (modules/utilities), not here. Hangs from the frame's top edge
// (Drawers.qml); the clock, or hovering that edge, opens it.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets
import qs.services
import qs.components

Item {
    id: root

    property bool shown: false

    implicitWidth: row.implicitWidth + 2 * Look.padding.large
    implicitHeight: row.implicitHeight + 2 * Look.padding.large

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

    component Card: Rectangle {
        color: Look.layer(1)
        radius: Look.rounding.normal
    }

    // One resource as a vertical pill, filled from the bottom by its load,
    // with its load and, where there is a sensor, its temperature under it.
    // The fill turns amber, then red, with the worse of load and heat.
    component Resource: ColumnLayout {
        id: resource

        property real value: 0
        // Degrees Celsius; 0 for none.
        property real temp: 0
        property string icon: ""
        property string name: ""

        // Heat counts from 50 °C, and 90 °C is as bad as full load.
        readonly property real strain: Math.max(resource.value, resource.temp > 0 ? (resource.temp - 50) / 40 : 0)
        readonly property color tint: resource.strain < 0.6 ? Look.c.primary : (resource.strain < 0.85 ? Look.c.warning : Look.c.error)

        Layout.fillHeight: true
        spacing: Look.spacing.small / 2

        Rectangle {
            id: track

            Layout.alignment: Qt.AlignHCenter
            Layout.fillHeight: true
            Layout.bottomMargin: Look.spacing.small / 2
            implicitWidth: Look.iconSize + 2 * Look.padding.normal
            implicitHeight: Math.round(Look.fontSize * 8)
            radius: width / 2
            color: Look.layer(3)

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: Math.max(track.width, track.height * Math.max(0, Math.min(1, resource.value)))
                radius: track.radius
                color: resource.tint

                Behavior on height {
                    Anim {}
                }

                Behavior on color {
                    CAnim {}
                }
            }

            Glyph {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: (track.width - height) / 2
                text: resource.icon
                fill: 1
                color: Look.c.on_primary
            }
        }

        StyledText {
            Layout.alignment: Qt.AlignHCenter
            text: resource.name
            font.pixelSize: Look.fontSizes.small
            color: Look.c.on_surface_dim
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
            font.pixelSize: Look.fontSizes.small
            color: resource.strain >= 0.6 ? resource.tint : Look.c.on_surface_dim
        }
    }

    RowLayout {
        id: row

        anchors.centerIn: parent
        spacing: Look.spacing.normal

        // Time, date and the month.
        Card {
            Layout.fillHeight: true
            implicitWidth: when.implicitWidth + 2 * Look.padding.large
            implicitHeight: when.implicitHeight + 2 * Look.padding.large

            ColumnLayout {
                id: when

                anchors.centerIn: parent
                spacing: Look.spacing.small

                StyledText {
                    text: Qt.formatDateTime(clock.date, "HH:mm")
                    font.pixelSize: Look.fontSizes.extraLarge
                    font.bold: true
                    color: Look.c.primary
                }

                StyledText {
                    text: Qt.formatDateTime(clock.date, "dddd d MMMM")
                    color: Look.c.on_surface_dim
                }

                DayOfWeekRow {
                    Layout.fillWidth: true
                    delegate: StyledText {
                        required property string shortName

                        text: shortName.slice(0, 2)
                        horizontalAlignment: Text.AlignHCenter
                        font.pixelSize: Look.fontSizes.small
                        color: Look.c.on_surface_dim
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

                        implicitWidth: Look.iconSize + Look.padding.small * 2
                        implicitHeight: implicitWidth
                        radius: height / 2
                        color: today ? Look.c.primary : "transparent"

                        StyledText {
                            anchors.centerIn: parent
                            text: parent.model.day
                            font.pixelSize: Look.fontSizes.small
                            color: parent.today ? Look.c.on_primary : (parent.model.month === grid.month ? Look.c.on_surface : Look.c.on_surface_dim)
                            opacity: parent.model.month === grid.month ? 1 : 0.5
                        }
                    }
                }
            }
        }

        // What is playing.
        Card {
            Layout.fillHeight: true
            implicitWidth: Math.round(Look.fontSize * 18)

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Look.padding.large
                spacing: Look.spacing.small

                ClippingRectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Look.rounding.small
                    color: Look.layer(2)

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
                        font.pixelSize: Look.iconSize * 2
                        color: Look.c.on_surface_dim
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
                    color: Look.c.on_surface_dim
                    horizontalAlignment: Text.AlignHCenter
                }

                Rectangle {
                    Layout.fillWidth: true
                    visible: Players.length > 0
                    implicitHeight: 4
                    radius: 2
                    color: Look.layer(3)

                    Rectangle {
                        width: parent.width * Math.min(1, Players.position / Math.max(1, Players.length))
                        height: parent.height
                        radius: parent.radius
                        color: Look.c.primary
                    }
                }

                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: Look.spacing.small
                    enabled: Players.has

                    IconButton {
                        icon: Icons.previous
                        onClicked: Players.previous()
                    }

                    IconButton {
                        icon: Players.playing ? Icons.pause : Icons.play
                        filled: true
                        size: Look.iconSize + 2 * Look.padding.normal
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
            implicitWidth: resources.implicitWidth + 2 * Look.padding.large
            implicitHeight: resources.implicitHeight + 2 * Look.padding.large

            RowLayout {
                id: resources

                anchors.fill: parent
                anchors.margins: Look.padding.large
                spacing: Look.spacing.normal

                Resource {
                    value: SysStats.cpu
                    temp: SysStats.cpuTemp
                    icon: Icons.cpu
                    name: "CPU"
                }

                Resource {
                    value: SysStats.memory
                    icon: Icons.ram
                    name: "RAM"
                }

                Resource {
                    visible: SysStats.hasGpu
                    value: SysStats.gpu
                    temp: SysStats.gpuTemp
                    icon: Icons.gpu
                    name: "GPU"
                }

                Resource {
                    value: SysStats.disk
                    icon: Icons.disk
                    name: "Disk"
                }
            }
        }
    }
}
