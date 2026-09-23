// A small clickable pill: a tab, an option in a segmented control, a toggle,
// a button. The switcher is largely rows of these, so the hover and selected
// states are written once here rather than four times over.
//
// `enabled` comes from Item and propagates to the MouseArea, so a disabled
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

    implicitWidth: layout.implicitWidth + 3 * Look.pad
    implicitHeight: layout.implicitHeight + Look.pad

    radius: Look.innerRadius()
    opacity: root.enabled ? 1 : 0.4

    color: {
        if (root.selected)
            return Look.fade(Look.c.primary, root.hovered ? 1 : 0.9);
        return Look.fade(Look.c.overlay, root.hovered ? 1 : 0);
    }

    border.width: root.selected ? 0 : Look.border
    border.color: root.hovered ? Look.c.border_active : Look.c.border

    Behavior on color {
        ColorAnimation {
            duration: 120
        }
    }

    Behavior on border.color {
        ColorAnimation {
            duration: 120
        }
    }

    Row {
        id: layout

        anchors.centerIn: parent
        spacing: Math.round(Look.pad / 2)

        Glyph {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.glyph !== ""
            text: root.glyph
            color: root.selected ? Look.c.on_primary : Look.c.on_surface
        }

        StyledText {
            anchors.verticalCenter: parent.verticalCenter
            visible: root.text !== ""
            text: root.text
            color: root.selected ? Look.c.on_primary : Look.c.on_surface
        }
    }

    MouseArea {
        id: pointer

        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor

        onClicked: root.clicked()
    }
}
