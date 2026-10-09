// The overview, laid out as caelestia's: the weather and who is here on
// top, the time, the month and how hard the machine is working below, and
// what is playing down the right. The weather is as wide as the player, so
// the user card sits in the middle.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Shapes
import Quickshell
import Quickshell.Io
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.components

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

    // Who, on what, for how long. The avatar is ~/.face, as display
    // managers use it.
    Card {
        Layout.row: 0
        Layout.column: 2
        Layout.columnSpan: 3
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: user.implicitWidth + 2 * Style.padding.large
        implicitHeight: user.implicitHeight + 2 * Style.padding.large

        RowLayout {
            id: user

            anchors.centerIn: parent
            spacing: Style.spacing.larger

            ClippingRectangle {
                implicitWidth: Math.round(Theme.fontSize * 5)
                implicitHeight: implicitWidth
                radius: width / 2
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
                    font.pixelSize: Style.iconSizes.large
                    color: Theme.c.primary
                }
            }

            GridLayout {
                columns: 2
                rowSpacing: Style.spacing.small / 2
                columnSpacing: Style.spacing.small

                Mark {
                    text: ""
                    color: Theme.c.tertiary
                }

                StyledText {
                    text: Quickshell.env("USER") + "@" + hostname.text().trim()
                    font.bold: true
                }

                Glyph {
                    text: Icons.desktop
                    color: Theme.c.tertiary
                }

                StyledText {
                    text: "Hyprland"
                }

                Glyph {
                    text: Icons.clock
                    color: Theme.c.tertiary
                }

                StyledText {
                    text: "up " + root.since(SysStats.uptime)
                }
            }
        }
    }

    // What is playing: the cover with the track's progress arched over it,
    // the track, the controls, and a cat drumming at the music's tempo.
    Card {
        id: player

        readonly property real progress: Players.length > 0 ? Players.position / Players.length : 0
        property real shownProgress: player.progress

        Behavior on shownProgress {
            Anim {
                duration: Style.anim.durations.large
            }
        }

        Layout.row: 0
        Layout.column: 5
        Layout.rowSpan: 2
        Layout.preferredWidth: root.side
        Layout.fillHeight: true

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Style.padding.large
            spacing: Style.spacing.small

            Item {
                id: disc

                readonly property real thickness: Math.round(Theme.fontSize * 0.45)
                readonly property real gap: Style.spacing.small

                Layout.fillWidth: true
                Layout.preferredHeight: width

                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        strokeColor: Theme.layer(3)
                        strokeWidth: disc.thickness
                        fillColor: "transparent"
                        capStyle: ShapePath.RoundCap

                        PathAngleArc {
                            centerX: disc.width / 2
                            centerY: disc.height / 2
                            radiusX: (disc.width - disc.thickness) / 2
                            radiusY: radiusX
                            startAngle: -180
                            sweepAngle: 180
                        }
                    }

                    ShapePath {
                        strokeColor: Theme.c.primary
                        strokeWidth: disc.thickness
                        fillColor: "transparent"
                        capStyle: ShapePath.RoundCap

                        PathAngleArc {
                            centerX: disc.width / 2
                            centerY: disc.height / 2
                            radiusX: (disc.width - disc.thickness) / 2
                            radiusY: radiusX
                            startAngle: -180
                            sweepAngle: 180 * player.shownProgress
                        }
                    }
                }

                ClippingRectangle {
                    anchors.fill: parent
                    anchors.margins: disc.thickness + disc.gap
                    radius: width / 2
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
                        font.pixelSize: Style.iconSizes.large
                        color: Theme.c.on_surface_dim
                    }
                }
            }

            StyledText {
                Layout.fillWidth: true
                text: Players.has ? (Players.title || "Unknown title") : "Nothing playing"
                font.bold: true
                color: Theme.c.primary
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignHCenter
            }

            StyledText {
                Layout.fillWidth: true
                visible: Players.has
                text: Players.album || "Unknown album"
                font.pixelSize: Style.fontSizes.small
                color: Theme.c.on_surface_dim
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignHCenter
            }

            StyledText {
                Layout.fillWidth: true
                visible: Players.has
                text: Players.artist || "Unknown artist"
                color: Theme.c.secondary
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignHCenter
            }

            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                spacing: Style.spacing.small
                enabled: Players.has

                IconButton {
                    icon: Icons.previous
                    onClicked: Players.previous()
                }

                IconButton {
                    icon: Players.playing ? Icons.pause : Icons.play
                    filled: true
                    onClicked: Players.playPause()
                }

                IconButton {
                    icon: Icons.next
                    onClicked: Players.next()
                }
            }

            // From caelestia's assets. Its native pace is a 300 BPM track.
            AnimatedImage {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: Math.round(Theme.fontSize * 3)
                source: Qt.resolvedUrl("../../assets/bongocat.gif")
                playing: Players.playing
                speed: Cava.bpm / 300
                fillMode: Image.PreserveAspectFit
                asynchronous: true
            }
        }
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

    // The month. The wheel moves between months, a middle click comes back.
    Card {
        id: month

        property int offset: 0
        readonly property date shown: new Date(clock.date.getFullYear(), clock.date.getMonth() + month.offset, 1)

        Layout.row: 1
        Layout.column: 1
        Layout.columnSpan: 3
        Layout.fillWidth: true
        Layout.fillHeight: true
        implicitWidth: calendar.implicitWidth + 2 * Style.padding.large
        implicitHeight: calendar.implicitHeight + 2 * Style.padding.large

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
            spacing: Style.spacing.small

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
                    font.pixelSize: Style.fontSizes.small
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

                    implicitWidth: Style.iconSize + Style.padding.small * 2
                    implicitHeight: implicitWidth
                    radius: height / 2
                    color: today ? Theme.c.primary : "transparent"

                    StyledText {
                        anchors.centerIn: parent
                        text: parent.model.day
                        font.pixelSize: Style.fontSizes.small
                        color: parent.today ? Theme.c.on_primary : Theme.c.on_surface
                        opacity: parent.model.month === grid.month ? 1 : 0.35
                    }
                }
            }
        }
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
