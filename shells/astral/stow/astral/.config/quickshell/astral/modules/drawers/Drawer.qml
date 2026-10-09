// A panel that slides out of the frame.
//
// `edge` is the inner edge of the frame it hangs from; the parent anchors it
// there. It grows from zero depth to its content's size and back, clipping as
// it goes, and the content rides with its outer side so it slides in rather
// than being uncovered. The background is not drawn here but by a
// DrawerShape in Drawers.qml, inside the same layer as the frame, so that
// panel and frame are one translucent surface rather than two overlapping.

import QtQuick
import qs.services
import qs.lib.components

Item {
    id: root

    property string edge: "top"
    property bool open: false
    property real contentWidth: 0
    property real contentHeight: 0
    // Whether its start (top, or left) sits in the frame's corner rather
    // than along the edge, so it flares into the other edge too.
    property bool flushStart: false
    // Likewise its end (bottom, or right).
    property bool flushEnd: false

    default property alias content: body.data

    readonly property bool vertical: root.edge === "left" || root.edge === "right"
    // The pointer is on it, or still held down after pressing on it: a drag
    // that strays outside, over a slider or the lyrics, keeps it open.
    readonly property bool hovered: hover.hovered || press.active

    property real progress: root.open ? 1 : 0

    Behavior on progress {
        Anim {}
    }

    width: root.vertical ? root.contentWidth * root.progress : root.contentWidth
    height: root.vertical ? root.contentHeight : root.contentHeight * root.progress
    visible: root.progress > 0
    clip: true

    HoverHandler {
        id: hover
    }

    // Passive: sees the press without taking it from the controls.
    PointHandler {
        id: press
    }

    Item {
        id: body

        width: root.contentWidth
        height: root.contentHeight
        x: root.edge === "left" ? root.width - root.contentWidth : 0
        y: root.edge === "top" ? root.height - root.contentHeight : 0
    }
}
