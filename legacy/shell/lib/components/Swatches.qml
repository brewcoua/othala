// A palette, as a row of dots. Enough of a theme to tell two of them apart at
// a glance without rendering either.

import QtQuick
import qs.lib.services
import qs.services

Row {
    id: root

    required property var colors
    property var roles: ["primary", "secondary", "tertiary", "accent", "surface", "on_surface"]
    property int dot: Math.round(Theme.fontSize * 0.9)

    spacing: Style.padding.small

    Repeater {
        model: root.colors ? root.roles : []

        delegate: Rectangle {
            required property string modelData

            width: root.dot
            height: root.dot
            radius: Math.round(root.dot / 2)
            color: root.colors[modelData] || "transparent"
            border.width: 1
            border.color: Theme.fade(Theme.c.base, 0.4)
        }
    }
}
