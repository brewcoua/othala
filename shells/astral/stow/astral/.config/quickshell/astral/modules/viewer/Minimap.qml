// The image viewer's overview: the whole picture, small, with what the view
// shows outlined and the rest dimmed. Only while the picture is larger than
// the view, and then on a pan or a zoom, or with the pointer over its corner,
// fading out once both have stopped; a click or a drag on it brings that
// point to the view's centre.
//
// Sizes are in the picture's own pixels, turned as it is shown: `naturalWidth`
// and `naturalHeight` as the viewer computes them.

import QtQuick
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

ClippingRectangle {
    id: root

    property real naturalWidth: 0
    property real naturalHeight: 0
    property real zoom: 1
    property point offset: Qt.point(0, 0)
    property size viewport: Qt.size(0, 0)

    // The offset that puts this point, in the overview, at the view's centre.
    signal navigate(real x, real y)

    readonly property bool needed: root.naturalWidth * root.zoom > root.viewport.width + 1 || root.naturalHeight * root.zoom > root.viewport.height + 1
    readonly property bool shown: root.needed && (awake.running || hover.hovered || drag.pressed)
    readonly property real longest: Math.round(Theme.fontSize * 11)
    // The overview's pixels for one of the picture's.
    readonly property real ratio: root.naturalWidth > 0 && root.naturalHeight > 0 ? root.longest / Math.max(root.naturalWidth, root.naturalHeight) : 0

    // The view, in the overview, clipped to it.
    readonly property real x0: Math.max(0, (root.naturalWidth / 2 - (root.offset.x + root.viewport.width / 2) / root.zoom) * root.ratio)
    readonly property real y0: Math.max(0, (root.naturalHeight / 2 - (root.offset.y + root.viewport.height / 2) / root.zoom) * root.ratio)
    readonly property real x1: Math.min(root.width, (root.naturalWidth / 2 - (root.offset.x - root.viewport.width / 2) / root.zoom) * root.ratio)
    readonly property real y1: Math.min(root.height, (root.naturalHeight / 2 - (root.offset.y - root.viewport.height / 2) / root.zoom) * root.ratio)

    function go(x: real, y: real): void {
        root.navigate((root.naturalWidth / 2 - x / root.ratio) * root.zoom, (root.naturalHeight / 2 - y / root.ratio) * root.zoom);
    }

    implicitWidth: Math.round(root.naturalWidth * root.ratio)
    implicitHeight: Math.round(root.naturalHeight * root.ratio)
    radius: Style.rounding.small
    color: Theme.c.surface
    border.width: Math.max(1, Theme.border)
    border.color: Theme.c.border
    // Kept visible while needed, though transparent, so the pointer coming
    // over its corner can bring it back.
    opacity: root.shown ? 1 : 0
    visible: root.needed

    onOffsetChanged: awake.restart()
    onZoomChanged: awake.restart()

    Behavior on opacity {
        Anim {
            curve: "standard"
        }
    }

    // Decoded small: a second full-size copy is what this must not cost.
    Image {
        anchors.centerIn: parent
        width: Viewer.rotation % 180 !== 0 ? root.height : root.width
        height: Viewer.rotation % 180 !== 0 ? root.width : root.height
        rotation: Viewer.rotation
        source: "file://" + Viewer.path
        sourceSize: Qt.size(root.longest * 2, root.longest * 2)
        fillMode: Image.PreserveAspectFit
        asynchronous: true
        autoTransform: true
        cache: false
        smooth: true
    }

    // The dim, in four pieces around the view.
    Item {
        anchors.fill: parent

        readonly property color dim: Theme.fade(Theme.c.base, 0.55)

        Rectangle {
            width: parent.width
            height: root.y0
            color: parent.dim
        }

        Rectangle {
            y: root.y1
            width: parent.width
            height: parent.height - root.y1
            color: parent.dim
        }

        Rectangle {
            y: root.y0
            width: root.x0
            height: root.y1 - root.y0
            color: parent.dim
        }

        Rectangle {
            x: root.x1
            y: root.y0
            width: parent.width - root.x1
            height: root.y1 - root.y0
            color: parent.dim
        }

        Rectangle {
            x: root.x0
            y: root.y0
            width: root.x1 - root.x0
            height: root.y1 - root.y0
            color: "transparent"
            border.width: 2
            border.color: Theme.c.primary
        }
    }

    Timer {
        id: awake

        interval: 1500
    }

    HoverHandler {
        id: hover
    }

    MouseArea {
        id: drag

        anchors.fill: parent
        // Not while faded out: a click there is meant for the picture.
        enabled: root.shown
        cursorShape: Qt.PointingHandCursor
        onPressed: mouse => root.go(mouse.x, mouse.y)
        onPositionChanged: mouse => root.go(mouse.x, mouse.y)
    }
}
