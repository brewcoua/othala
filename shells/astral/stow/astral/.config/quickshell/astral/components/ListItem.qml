// One row in a list: an icon, a title, a dimmer subtitle and, at the end,
// whatever the row puts there (`trailing`). The whole row is clickable.

import QtQuick
import QtQuick.Layouts
import qs.services

Rectangle {
    id: root

    property string icon: ""
    property string title: ""
    property string subtitle: ""
    property bool active: false

    default property alias trailing: end.data

    signal clicked

    implicitWidth: row.implicitWidth + 2 * Theme.padding.normal
    implicitHeight: Math.max(Theme.iconSize * 2, row.implicitHeight + 2 * Theme.padding.small)
    radius: Theme.rounding.small
    color: root.active ? Theme.fade(Theme.c.primary, 0.16) : "transparent"

    // Under the row rather than over it, so controls in `trailing` still
    // get their own clicks.
    StateLayer {
        onClicked: root.clicked()
    }

    RowLayout {
        id: row

        anchors.fill: parent
        anchors.leftMargin: Theme.padding.normal
        anchors.rightMargin: Theme.padding.normal
        spacing: Theme.spacing.normal

        Glyph {
            visible: root.icon !== ""
            text: root.icon
            fill: root.active ? 1 : 0
            color: root.active ? Theme.c.primary : Theme.c.on_surface
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0

            StyledText {
                Layout.fillWidth: true
                text: root.title
                font.bold: root.active
            }

            StyledText {
                Layout.fillWidth: true
                visible: root.subtitle !== ""
                text: root.subtitle
                font.pixelSize: Theme.fontSizes.small
                color: Theme.c.on_surface_dim
            }
        }

        Row {
            id: end

            spacing: Theme.spacing.small
        }
    }
}
