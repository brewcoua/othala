// The dashboard: the time and a calendar, what is playing, and how hard the
// machine is working. Hangs from the frame's top edge (Drawers.qml); the
// clock opens it.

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

        // The machine.
        Card {
            Layout.fillHeight: true
            implicitWidth: gauges.implicitWidth + 2 * Look.padding.large

            ColumnLayout {
                id: gauges

                anchors.centerIn: parent
                spacing: Look.spacing.normal

                Gauge {
                    value: SysStats.cpu
                    icon: Icons.cpu
                    label: Math.round(SysStats.cpu * 100) + "%"
                }

                Gauge {
                    value: SysStats.memory
                    icon: Icons.ram
                    label: (SysStats.memoryUsed / 1073741824).toFixed(1) + " GiB"
                }

                Gauge {
                    value: SysStats.disk
                    icon: Icons.disk
                    label: Math.round(SysStats.disk * 100) + "%"
                }
            }
        }
    }
}
