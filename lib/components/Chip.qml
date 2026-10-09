// A small clickable pill: a tab, an option in a segmented control, a toggle,
// a button. The control centre's pages use many of these, so the hover and
// selected states are written once here rather than once per page.
//
// `enabled` comes from Item and propagates to the StateLayer, so a disabled
// chip only has to look disabled.

import QtQuick
import qs.lib.services
import qs.services

Rectangle {
    id: root

    property string text: ""
    property string glyph: ""
    property bool selected: false

    signal clicked

    readonly property bool hovered: pointer.containsMouse
    readonly property color foreground: root.selected ? Theme.c.on_primary : Theme.c.on_surface

    implicitWidth: layout.implicitWidth + 2 * (root.text === "" ? Style.padding.small : Style.padding.larger)
    implicitHeight: Style.iconSize + 2 * Style.padding.small

    radius: Math.min(root.height / 2, Style.rounding.normal)
    opacity: root.enabled ? 1 : 0.4
    color: root.selected ? Theme.c.primary : Theme.layer(2)

    border.width: root.selected ? 0 : Theme.border
    border.color: root.hovered ? Theme.c.border_active : Theme.c.border

    Behavior on color {
        CAnim {}
    }

    Behavior on border.color {
        CAnim {}
    }

    Row {
        id: layout

        anchors.centerIn: parent
        spacing: Style.spacing.small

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
