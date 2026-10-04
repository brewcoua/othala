// A bar module's clickable body.
//
// Children stack down the bar and the pill sizes itself to them, so a module
// never has to state its length. Across the bar it is one icon thick, so a
// pill holding only text lines up with one holding an icon, and the layout
// centres each child, which a plain Column does not. Hover, click,
// right-click and scroll are all the bar ever needs from a pointer.

import QtQuick
import QtQuick.Layouts
import qs.services

Rectangle {
    id: root

    default property alias content: layout.data

    property bool highlight: false
    property real hpad: Theme.padding.normal
    // The popout that hovering opens beside the bar (Ui.hoverPopout), if any,
    // and what it is about.
    property string popout: ""
    property var popoutData: null

    signal clicked
    signal rightClicked
    signal middleClicked
    signal scrolled(int delta)

    readonly property bool hovered: pointer.containsMouse

    onHoveredChanged: {
        if (root.popout === "")
            return;
        if (root.hovered)
            Ui.hoverPopout(root.popout, root, root.popoutData);
        else
            Ui.leavePopout(root);
    }

    readonly property real thickness: Theme.iconSize + 2 * Theme.padding.small

    // Never shorter than it is thick, so an icon alone sits in a circle.
    implicitWidth: root.thickness
    implicitHeight: Math.max(root.thickness, layout.implicitHeight + 2 * root.hpad)

    radius: Math.min(root.height / 2, Theme.rounding.normal)
    color: root.highlight ? Theme.c.primary : "transparent"

    Behavior on color {
        CAnim {}
    }

    // A layout's items sit on its left by default, so a number above a
    // wider icon would lean left.
    ColumnLayout {
        id: layout

        anchors.centerIn: parent
        spacing: Theme.spacing.small

        onChildrenChanged: {
            for (const child of layout.children)
                child.Layout.alignment = Qt.AlignHCenter;
        }
    }

    StateLayer {
        id: pointer

        colour: root.highlight ? Theme.c.on_primary : Theme.c.on_surface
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
