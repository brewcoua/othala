// A bar module's clickable body.
//
// Children stack down the bar and the pill sizes itself to them, so a module
// never has to state its length. Across the bar it is one icon thick, so a
// pill holding only text lines up with one holding an icon, and the layout
// centres each child, which a plain Column does not. Hover, click,
// right-click and scroll are all the bar ever needs from a pointer. Hovering
// opens nothing: a pill with a popout opens it on a click, and is
// highlighted while it is open.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Rectangle {
    id: root

    default property alias content: layout.data

    property bool highlight: Ui.popoutItem === root
    property real hpad: Style.padding.normal
    // The popout a click opens beside the bar (Ui.togglePopout), if any, and
    // what it is about. A pill with one does not emit `clicked`.
    property string popout: ""
    property var popoutData: null

    signal clicked
    signal rightClicked
    signal middleClicked
    signal scrolled(int delta)

    readonly property real thickness: Style.iconSize + 2 * Style.padding.small

    // Never shorter than it is thick, so an icon alone sits in a circle.
    implicitWidth: root.thickness
    implicitHeight: Math.max(root.thickness, layout.implicitHeight + 2 * root.hpad)

    radius: Math.min(root.height / 2, Style.rounding.normal)
    color: root.highlight ? Theme.c.primary : "transparent"

    Behavior on color {
        CAnim {}
    }

    // A layout's items sit on its left by default, so a number above a
    // wider icon would lean left.
    ColumnLayout {
        id: layout

        anchors.centerIn: parent
        spacing: Style.spacing.small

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
            else if (root.popout !== "")
                Ui.togglePopout(root.popout, root, root.popoutData, false);
            else
                root.clicked();
        }

        onWheel: event => {
            root.scrolled(event.angleDelta.y > 0 ? 1 : -1);
            event.accepted = true;
        }
    }
}
