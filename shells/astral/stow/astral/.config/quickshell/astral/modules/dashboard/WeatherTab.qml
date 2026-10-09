// The weather (services/Weather.qml): now, the next day by the hour, and
// the week.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

ColumnLayout {
    id: root

    readonly property var today: Weather.daily[0] ?? null
    // The week's range, for the temperature bars.
    readonly property real low: Math.min(...Weather.daily.map(d => d.min))
    readonly property real high: Math.max(...Weather.daily.map(d => d.max))

    spacing: Style.spacing.normal

    StyledText {
        visible: !Weather.ready
        Layout.alignment: Qt.AlignHCenter
        Layout.margins: Style.padding.large
        text: Weather.error || "Fetching the weather"
        color: Theme.c.on_surface_dim
    }

    RowLayout {
        visible: Weather.ready
        Layout.fillWidth: true
        spacing: Style.spacing.normal

        // Now.
        Card {
            Layout.fillHeight: true
            implicitWidth: Math.round(Theme.fontSize * 20)
            implicitHeight: now.implicitHeight + 2 * Style.padding.large

            ColumnLayout {
                id: now

                anchors.fill: parent
                anchors.margins: Style.padding.large
                spacing: Style.spacing.small

                RowLayout {
                    spacing: Style.spacing.small

                    Glyph {
                        text: Icons.location
                        color: Theme.c.on_surface_dim
                    }

                    StyledText {
                        text: Weather.city
                        color: Theme.c.on_surface_dim
                    }
                }

                RowLayout {
                    spacing: Style.spacing.larger

                    Glyph {
                        text: Weather.ready ? Icons.weather(Weather.current.code, Weather.current.day) : ""
                        font.pixelSize: Style.iconSizes.extraLarge
                        color: Theme.c.tertiary
                    }

                    ColumnLayout {
                        spacing: 0

                        StyledText {
                            text: Weather.ready ? Math.round(Weather.current.temp) + "°" : ""
                            font.pixelSize: Style.fontSizes.extraLarge
                            font.bold: true
                            color: Theme.c.primary
                        }

                        StyledText {
                            text: Weather.ready ? Weather.describe(Weather.current.code) : ""
                        }
                    }
                }

                Repeater {
                    model: Weather.ready ? [[Icons.temperature, "Feels like " + Math.round(Weather.current.feels) + "°"], [Icons.humidity, Math.round(Weather.current.humidity) + "% humidity"], [Icons.wind, Math.round(Weather.current.wind) + " km/h"], [Icons.sunrise, root.today ? Qt.formatTime(root.today.sunrise, "HH:mm") + "   " + Qt.formatTime(root.today.sunset, "HH:mm") : ""]] : []

                    RowLayout {
                        required property var modelData

                        spacing: Style.spacing.small

                        Glyph {
                            text: modelData[0]
                            color: Theme.c.on_surface_dim
                        }

                        StyledText {
                            text: modelData[1]
                            color: Theme.c.on_surface_dim
                        }
                    }
                }
            }
        }

        // The week.
        Card {
            Layout.fillWidth: true
            Layout.fillHeight: true
            implicitWidth: Math.round(Theme.fontSize * 24)
            implicitHeight: week.implicitHeight + 2 * Style.padding.large

            ColumnLayout {
                id: week

                anchors.fill: parent
                anchors.margins: Style.padding.large
                spacing: Style.spacing.small

                Repeater {
                    model: Weather.daily

                    RowLayout {
                        id: day

                        required property var modelData
                        required property int index

                        spacing: Style.spacing.small

                        StyledText {
                            Layout.preferredWidth: Theme.fontSize * 4
                            text: day.index === 0 ? "Today" : Qt.formatDate(day.modelData.date, "ddd")
                            font.bold: day.index === 0
                        }

                        Glyph {
                            text: Icons.weather(day.modelData.code, true)
                            color: Theme.c.tertiary
                        }

                        StyledText {
                            Layout.preferredWidth: Theme.fontSize * 3
                            text: day.modelData.rain > 0 ? day.modelData.rain + "%" : ""
                            font.pixelSize: Style.fontSizes.small
                            color: Theme.c.primary
                            horizontalAlignment: Text.AlignRight
                        }

                        StyledText {
                            Layout.preferredWidth: Theme.fontSize * 2.5
                            text: Math.round(day.modelData.min) + "°"
                            color: Theme.c.on_surface_dim
                            horizontalAlignment: Text.AlignRight
                        }

                        // The day's range within the week's.
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 6
                            radius: 3
                            color: Theme.layer(3)

                            Rectangle {
                                readonly property real span: Math.max(1, root.high - root.low)

                                x: parent.width * (day.modelData.min - root.low) / span
                                width: Math.max(parent.height, parent.width * (day.modelData.max - day.modelData.min) / span)
                                height: parent.height
                                radius: parent.radius
                                color: Theme.c.primary
                            }
                        }

                        StyledText {
                            Layout.preferredWidth: Theme.fontSize * 2.5
                            text: Math.round(day.modelData.max) + "°"
                            font.bold: true
                        }
                    }
                }
            }
        }
    }

    // The next 24 hours, every other hour.
    Card {
        visible: Weather.ready
        Layout.fillWidth: true
        implicitHeight: hours.implicitHeight + 2 * Style.padding.large

        RowLayout {
            id: hours

            anchors.fill: parent
            anchors.margins: Style.padding.large
            spacing: Style.spacing.small
            uniformCellSizes: true

            Repeater {
                model: Weather.hourly.filter((h, i) => i % 2 === 0)

                ColumnLayout {
                    required property var modelData

                    Layout.fillWidth: true
                    spacing: Style.spacing.small / 2

                    StyledText {
                        Layout.alignment: Qt.AlignHCenter
                        text: Qt.formatTime(modelData.time, "HH")
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }

                    Glyph {
                        Layout.alignment: Qt.AlignHCenter
                        text: Icons.weather(modelData.code, modelData.time.getHours() >= 7 && modelData.time.getHours() < 20)
                        color: Theme.c.tertiary
                    }

                    StyledText {
                        Layout.alignment: Qt.AlignHCenter
                        text: Math.round(modelData.temp) + "°"
                    }
                }
            }
        }
    }
}
