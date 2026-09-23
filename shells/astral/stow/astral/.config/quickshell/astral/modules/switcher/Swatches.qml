// A palette, as a row of dots. Enough of a look to tell two of them apart at
// a glance without rendering either.

import QtQuick
import qs.services

Row {
    id: root

    required property var colors
    property var roles: ["primary", "secondary", "tertiary", "accent", "surface", "on_surface"]
    property int dot: Math.round(Look.fontSize * 0.9)

    spacing: Math.round(Look.pad / 2)

    Repeater {
        model: root.colors ? root.roles : []

        delegate: Rectangle {
            required property string modelData

            width: root.dot
            height: root.dot
            radius: Math.round(root.dot / 2)
            color: root.colors[modelData] || "transparent"
            border.width: 1
            border.color: Look.fade(Look.c.base, 0.4)
        }
    }
}
