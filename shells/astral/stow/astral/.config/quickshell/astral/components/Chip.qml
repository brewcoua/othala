// A small clickable pill: a tab, an option in a segmented control, a toggle,
// a button. The switcher is largely rows of these, so the hover and selected
// states are written once here rather than four times over.
//
// `enabled` comes from Item and propagates to the StateLayer, so a disabled
// chip only has to look disabled.

import QtQuick
import qs.services

Rectangle {
    id: root

    property string text: ""
    property string glyph: ""
    property bool selected: false

    signal clicked

    readonly property bool hovered: pointer.containsMouse
    readonly property color foreground: root.selected ? Look.c.on_primary : Look.c.on_surface

    implicitWidth: layout.implicitWidth + 2 * (root.text === "" ? Look.padding.small : Look.padding.larger)
    implicitHeight: Look.iconSize + 2 * Look.padding.small

    radius: Math.min(root.height / 2, Look.rounding.normal)
    opacity: root.enabled ? 1 : 0.4
    color: root.selected ? Look.c.primary : Look.layer(2)

    border.width: root.selected ? 0 : Look.border
    border.color: root.hovered ? Look.c.border_active : Look.c.border

    Behavior on color {
        CAnim {}
    }

    Behavior on border.color {
        CAnim {}
    }

    Row {
        id: layout

        anchors.centerIn: parent
        spacing: Look.spacing.small

        Glyph {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.glyph !== ""
            text: root.glyph
            fill: root.selected ? 1 : 0
            color: root.foreground
        }

        StyledText {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.text !== ""
            text: root.text
            color: root.foreground
        }
    }

    StateLayer {
        id: pointer

        colour: root.foreground
        onClicked: root.clicked()
    }
}
