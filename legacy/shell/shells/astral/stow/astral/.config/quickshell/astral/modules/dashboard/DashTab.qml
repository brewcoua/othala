// The overview, laid out as caelestia's: the weather and who is here on
// top, the time, the month and how hard the machine is working below, and
// what is playing down the right. The weather is as wide as the player, so
// the user card sits in the middle.

import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.lib.services
import qs.services
import qs.lib.components

GridLayout {
    id: root

    property bool shown: false

    readonly property real side: Math.round(Theme.fontSize * 15)
    // The time and the load bars flank the month at one width, as they share
    // its height.
    readonly property real flank: Math.max(time.implicitWidth + 3 * Style.padding.large, bars.implicitWidth + 2 * Style.padding.large)

    columns: 6
    rowSpacing: Style.spacing.normal
    columnSpacing: Style.spacing.normal

    SystemClock {
        id: clock

        precision: SystemClock.Seconds
    }

    // One of the three load bars: filled from the bottom, its icon under it.
    component Bar: ColumnLayout {
        id: bar

        property string icon: ""
        property real value: 0
        property color colour: Theme.c.primary
        property real shown: Math.max(0, Math.min(1, bar.value))

        Behavior on shown {
            Anim {
                duration: Style.anim.durations.large
            }
        }

        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Style.spacing.small

        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            Layout.fillHeight: true
            implicitWidth: Math.round(Theme.fontSize * 0.75)
            radius: width / 2
            color: Theme.layer(3)

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: Math.max(parent.width, parent.height * bar.shown)
                radius: parent.radius
                color: bar.colour
            }
        }

        Glyph {
            Layout.alignment: Qt.AlignHCenter
            text: bar.icon
            color: bar.colour
        }
    }

    // The weather, small; the Weather tab has the rest.
    Card {
        Layout.row: 0
        Layout.column: 0
        Layout.columnSpan: 2
        Layout.preferredWidth: root.side
        Layout.fillHeight: true
        implicitHeight: sky.implicitHeight + 2 * Style.padding.large

        RowLayout {
            id: sky

            anchors.centerIn: parent
            spacing: Style.spacing.normal

            Glyph {
                text: Weather.ready ? Icons.weather(Weather.current.code, Weather.current.day) : Icons.weather(2, true)
                font.pixelSize: Style.iconSizes.large
                color: Theme.c.tertiary
            }

            ColumnLayout {
                spacing: 0

                StyledText {
                    text: Weather.ready ? Math.round(Weather.current.temp) + "°C" : "--"
                    font.pixelSize: Style.fontSizes.large
                    font.bold: true
                    color: Theme.c.primary
                }

                StyledText {
                    text: Weather.ready ? Weather.describe(Weather.current.code) : Weather.error
                    color: Theme.c.on_surface_dim
                }
            }
        }
    }

    UserCard {
        Layout.row: 0
        Layout.column: 2
        Layout.columnSpan: 3
        Layout.fillWidth: true
        Layout.fillHeight: true
    }

    PlayerCard {
        Layout.row: 0
        Layout.column: 5
        Layout.rowSpan: 2
        Layout.preferredWidth: root.side
        Layout.fillHeight: true
    }

    // The time, hours over minutes.
    Card {
        Layout.row: 1
        Layout.column: 0
        Layout.fillHeight: true
        Layout.preferredWidth: root.flank

        ColumnLayout {
            id: time

            anchors.centerIn: parent
            spacing: 0

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Qt.formatDateTime(clock.date, "HH")
                font.pixelSize: Style.fontSizes.extraLarge
                font.bold: true
                color: Theme.c.primary
            }

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: "•••"
                color: Theme.c.tertiary
            }

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Qt.formatDateTime(clock.date, "mm")
                font.pixelSize: Style.fontSizes.extraLarge
                font.bold: true
                color: Theme.c.primary
            }

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                Layout.topMargin: Style.spacing.small
                text: Qt.formatDateTime(clock.date, "ddd, d")
                font.pixelSize: Style.fontSizes.small
                color: Theme.c.on_surface_dim
            }
        }
    }

    MonthCard {
        Layout.row: 1
        Layout.column: 1
        Layout.columnSpan: 3
        Layout.fillWidth: true
        Layout.fillHeight: true
        now: clock.date
        open: root.shown
    }

    // CPU, memory and disk, as bars.
    Card {
        Layout.row: 1
        Layout.column: 4
        Layout.fillHeight: true
        Layout.preferredWidth: root.flank

        RowLayout {
            id: bars

            anchors.fill: parent
            anchors.margins: Style.padding.large
            spacing: Style.spacing.normal

            Bar {
                icon: Icons.cpu
                value: SysStats.cpu
                colour: Theme.c.primary
            }

            Bar {
                icon: Icons.ram
                value: SysStats.memory
                colour: Theme.c.secondary
            }

            Bar {
                icon: Icons.storage
                value: SysStats.disk
                colour: Theme.c.tertiary
            }
        }
    }
}
