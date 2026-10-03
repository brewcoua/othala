// A bar module's clickable body.
//
// Children are laid out in a row and the pill sizes itself to them, so a
// module never has to state a width. The height is fixed to an icon's, so a
// pill holding only text lines up with one holding an icon, and RowLayout
// centres each child vertically, which a plain Row does not. Hover, click,
// right-click and scroll are all the bar ever needs from a pointer.

import QtQuick
import QtQuick.Layouts
import qs.services

Rectangle {
    id: root

    default property alias content: layout.data

    property bool highlight: false
    property real hpad: Look.padding.normal

    signal clicked
    signal rightClicked
    signal middleClicked
    signal scrolled(int delta)

    readonly property bool hovered: pointer.containsMouse

    implicitWidth: layout.implicitWidth + 2 * root.hpad
    implicitHeight: Look.iconSize + 2 * Look.padding.small

    radius: Math.min(root.height / 2, Look.rounding.normal)
    color: root.highlight ? Look.c.primary : "transparent"

    Behavior on color {
        CAnim {}
    }

    RowLayout {
        id: layout

        anchors.centerIn: parent
        spacing: Look.spacing.small
    }

    StateLayer {
        id: pointer

        colour: root.highlight ? Look.c.on_primary : Look.c.on_surface
        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton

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
