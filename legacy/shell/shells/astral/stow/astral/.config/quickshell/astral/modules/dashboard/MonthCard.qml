// The month. The wheel moves between months, a middle click comes back.

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Card {
    id: month

    property int offset: 0
    // The dashboard being open, and the clock's date.
    property bool open: false
    property date now: new Date()
    readonly property date shown: new Date(month.now.getFullYear(), month.now.getMonth() + month.offset, 1)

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

    onOpenChanged: month.offset = 0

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
