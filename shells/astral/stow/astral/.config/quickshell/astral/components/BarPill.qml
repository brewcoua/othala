// A bar module's clickable body.
//
// Children are laid out in a row and the pill sizes itself to them, so a
// module never has to state a width. Hover, click, right-click and scroll are
// all the bar ever needs from a pointer.

import QtQuick
import qs.services

Rectangle {
    id: root

    default property alias content: layout.data

    property bool highlight: false
    property real hpad: Look.pad

    signal clicked
    signal rightClicked
    signal middleClicked
    signal scrolled(int delta)

    readonly property bool hovered: pointer.containsMouse

    implicitWidth: layout.implicitWidth + 2 * root.hpad
    implicitHeight: layout.implicitHeight + Look.pad

    radius: Look.innerRadius()

    color: {
        if (root.highlight)
            return Look.fade(Look.c.primary, root.hovered ? 1 : 0.85);
        return Look.fade(Look.c.overlay, root.hovered ? 1 : 0);
    }

    Behavior on color {
        ColorAnimation {
            duration: 120
        }
    }

    Row {
        id: layout

        anchors.centerIn: parent
        spacing: Math.round(Look.pad / 2)
    }

    MouseArea {
        id: pointer

        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
        cursorShape: Qt.PointingHandCursor

        onClicked: event => {
            if (event.button === Qt.RightButton)
                root.rightClicked();
            else if (event.button === Qt.MiddleButton)
                root.middleClicked();
            else
                root.clicked();
        }

        onWheel: event => {
            root.scrolled(event.angleDelta.y > 0 ? 1 : -1);
            event.accepted = true;
        }
    }
}
