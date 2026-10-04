// The overview: who and where, the weather, the time, the month, how hard
// the machine is working, and what is playing.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import Quickshell.Widgets
import qs.services
import qs.components

GridLayout {
    id: root

    property bool shown: false

    columns: 4
    rowSpacing: Theme.spacing.normal
    columnSpacing: Theme.spacing.normal

    function since(seconds: real): string {
        const days = Math.floor(seconds / 86400);
        const hours = Math.floor(seconds % 86400 / 3600);
        const minutes = Math.floor(seconds % 3600 / 60);
        return days > 0 ? days + " d " + hours + " h" : (hours > 0 ? hours + " h " + minutes + " min" : minutes + " min");
    }

    SystemClock {
        id: clock

        precision: SystemClock.Seconds
    }

    FileView {
        id: hostname

        path: "/etc/hostname"
    }

    // Read first so a missing ~/.face is not an Image error on every open.
    FileView {
        id: faceFile

        path: Quickshell.env("HOME") + "/.face"
        printErrors: false
    }

    // Who, on what, for how long. The avatar is ~/.face, as display
    // managers use it.
    Card {
        Layout.columnSpan: 2
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: user.implicitWidth + 2 * Theme.padding.large
        implicitHeight: user.implicitHeight + 2 * Theme.padding.large

        RowLayout {
            id: user

            anchors.fill: parent
            anchors.margins: Theme.padding.large
            spacing: Theme.spacing.larger

            ClippingRectangle {
                implicitWidth: Math.round(Theme.fontSize * 5)
                implicitHeight: implicitWidth
                radius: Theme.rounding.normal
                color: Theme.layer(3)

                Image {
                    id: face

                    anchors.fill: parent
                    source: faceFile.loaded ? "file://" + faceFile.path : ""
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                }

                Glyph {
                    anchors.centerIn: parent
                    visible: face.status !== Image.Ready
                    text: Icons.person
                    fill: 1
                    font.pixelSize: Theme.iconSize * 2
                    color: Theme.c.primary
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.spacing.small / 2

                StyledText {
                    text: Quickshell.env("USER")
                    font.pixelSize: Theme.fontSizes.larger
                    font.bold: true
                    color: Theme.c.primary
                }

                StyledText {
                    text: "  " + hostname.text().trim()
                    color: Theme.c.on_surface_dim
                }

                StyledText {
                    text: "Hyprland"
                    color: Theme.c.on_surface_dim
                }

                StyledText {
                    text: "up " + root.since(SysStats.uptime)
                    color: Theme.c.on_surface_dim
                }
            }
        }
    }

    // The weather, small; the Weather tab has the rest.
    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: sky.implicitWidth + 2 * Theme.padding.large
        implicitHeight: sky.implicitHeight + 2 * Theme.padding.large

        ColumnLayout {
            id: sky

            anchors.centerIn: parent
            spacing: Theme.spacing.small / 2

            Glyph {
                Layout.alignment: Qt.AlignHCenter
                text: Weather.ready ? Icons.weather(Weather.current.code, Weather.current.day) : Icons.weather(2, true)
                font.pixelSize: Theme.iconSize * 2.5
                color: Theme.c.tertiary
            }

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Weather.ready ? Math.round(Weather.current.temp) + "°" : "--"
                font.pixelSize: Theme.fontSizes.large
                font.bold: true
            }

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Weather.ready ? Weather.describe(Weather.current.code) : Weather.error
                color: Theme.c.on_surface_dim
            }
        }
    }

    // What is playing, small; the Media tab has the rest.
    Card {
        Layout.rowSpan: 2
        Layout.fillHeight: true
        implicitWidth: Math.round(Theme.fontSize * 15)

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.padding.large
            spacing: Theme.spacing.small

            ClippingRectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: width
                radius: Theme.rounding.normal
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
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignHCenter
            }

            StyledText {
                Layout.fillWidth: true
                visible: Players.artist !== ""
                text: Players.artist
                color: Theme.c.on_surface_dim
                elide: Text.ElideRight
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

            Item {
                Layout.fillHeight: true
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

    // The time, hours over minutes.
    Card {
        Layout.fillHeight: true
        implicitWidth: time.implicitWidth + 2 * Theme.padding.large * 1.5

        ColumnLayout {
            id: time

            anchors.centerIn: parent
            spacing: 0

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Qt.formatDateTime(clock.date, "HH")
                font.pixelSize: Theme.fontSizes.extraLarge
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
                font.pixelSize: Theme.fontSizes.extraLarge
                font.bold: true
                color: Theme.c.primary
            }

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Qt.formatDateTime(clock.date, "ss")
                color: Theme.c.on_surface_dim
            }
        }
    }

    // The month. The wheel moves between months, a middle click comes back.
    Card {
        id: month

        property int offset: 0
        readonly property date shown: new Date(clock.date.getFullYear(), clock.date.getMonth() + month.offset, 1)

        Layout.fillHeight: true
        implicitWidth: calendar.implicitWidth + 2 * Theme.padding.large
        implicitHeight: calendar.implicitHeight + 2 * Theme.padding.large

        WheelHandler {
            acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
            onWheel: event => month.offset += event.angleDelta.y > 0 ? -1 : 1
        }

        TapHandler {
            acceptedButtons: Qt.MiddleButton
            onTapped: month.offset = 0
        }

        Connections {
            target: root

            function onShownChanged(): void {
                month.offset = 0;
            }
        }

        ColumnLayout {
            id: calendar

            anchors.centerIn: parent
            spacing: Theme.spacing.small

            StyledText {
                Layout.alignment: Qt.AlignHCenter
                text: Qt.formatDateTime(month.shown, "MMMM yyyy")
                font.bold: true
                color: month.offset === 0 ? Theme.c.on_surface : Theme.c.tertiary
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
                month: month.shown.getMonth()
                year: month.shown.getFullYear()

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
                        color: parent.today ? Theme.c.on_primary : Theme.c.on_surface
                        opacity: parent.model.month === grid.month ? 1 : 0.35
                    }
                }
            }
        }
    }

    // CPU, memory and disk, as rings.
    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: rings.implicitWidth + 2 * Theme.padding.large
        implicitHeight: rings.implicitHeight + 2 * Theme.padding.large

        ColumnLayout {
            id: rings

            anchors.centerIn: parent
            spacing: Theme.spacing.small

            Repeater {
                model: [
                    {
                        "icon": Icons.cpu,
                        "value": SysStats.cpu,
                        "temp": SysStats.cpuTemp
                    },
                    {
                        "icon": Icons.ram,
                        "value": SysStats.memory,
                        "temp": 0
                    },
                    {
                        "icon": Icons.storage,
                        "value": SysStats.disk,
                        "temp": 0
                    }
                ]

                Ring {
                    id: ring

                    required property var modelData

                    Layout.alignment: Qt.AlignHCenter
                    size: Math.round(Theme.fontSize * 3.6)
                    thickness: Math.round(Theme.fontSize * 0.4)
                    value: modelData.value
                    temp: modelData.temp

                    Glyph {
                        anchors.centerIn: parent
                        text: ring.modelData.icon
                        color: Theme.c.on_surface_dim
                    }
                }
            }
        }
    }
}
