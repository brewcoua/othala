// The background of one Drawer, in the coordinates of the window that holds
// both: a rounded panel whose two ends flare concavely into the frame, so it
// reads as the frame bulging out rather than a box laid on top of it.
//
// The outline is written once, for a drawer hanging from the top edge, in
// (u, v): u along the edge, v away from it. pt() maps that onto the drawer's
// real edge. Mapping onto the bottom or left edge mirrors the plane, which
// turns every arc the other way round, hence `turn`.
//
// A drawer with `flushStart` sits in a corner of the frame: its start lies
// along the perpendicular edge, so that end flares into that edge instead,
// and the first arc collapses to nothing. `flushEnd` does the same at the
// other end, with the last arc.

import QtQuick
import QtQuick.Shapes
import qs.lib.services
import qs.services

ShapePath {
    id: root

    required property Item drawer

    readonly property string edge: root.drawer.edge
    readonly property real length: root.drawer.vertical ? root.drawer.height : root.drawer.width
    readonly property real depth: root.drawer.vertical ? root.drawer.width : root.drawer.height
    readonly property real r: Math.max(0, Math.min(Style.rounding.large, root.depth / 2, root.length / 2))
    readonly property bool mirrored: root.edge === "bottom" || root.edge === "left"
    readonly property bool flush: root.drawer.flushStart
    readonly property bool flushEnd: root.drawer.flushEnd

    function pt(u: real, v: real): point {
        const d = root.drawer;
        switch (root.edge) {
        case "bottom":
            return Qt.point(d.x + u, d.y + d.height - v);
        case "left":
            return Qt.point(d.x + v, d.y + u);
        case "right":
            return Qt.point(d.x + d.width - v, d.y + u);
        default:
            return Qt.point(d.x + u, d.y + v);
        }
    }

    function turn(clockwise: bool): int {
        return (clockwise !== root.mirrored) ? PathArc.Clockwise : PathArc.Counterclockwise;
    }

    fillColor: Theme.c.surface
    strokeWidth: -1

    startX: root.pt(root.flush ? 0 : -root.r, 0).x
    startY: root.pt(root.flush ? 0 : -root.r, 0).y

    PathArc {
        x: root.pt(0, root.flush ? 0 : root.r).x
        y: root.pt(0, root.flush ? 0 : root.r).y
        radiusX: root.r
        radiusY: root.r
        direction: root.turn(true)
    }
    PathLine {
        x: root.pt(0, root.depth + (root.flush ? root.r : -root.r)).x
        y: root.pt(0, root.depth + (root.flush ? root.r : -root.r)).y
    }
    PathArc {
        x: root.pt(root.r, root.depth).x
        y: root.pt(root.r, root.depth).y
        radiusX: root.r
        radiusY: root.r
        direction: root.turn(root.flush)
    }
    PathLine {
        x: root.pt(root.length - root.r, root.depth).x
        y: root.pt(root.length - root.r, root.depth).y
    }
    PathArc {
        x: root.pt(root.length, root.depth + (root.flushEnd ? root.r : -root.r)).x
        y: root.pt(root.length, root.depth + (root.flushEnd ? root.r : -root.r)).y
        radiusX: root.r
        radiusY: root.r
        direction: root.turn(root.flushEnd)
    }
    PathLine {
        x: root.pt(root.length, root.flushEnd ? 0 : root.r).x
        y: root.pt(root.length, root.flushEnd ? 0 : root.r).y
    }
    PathArc {
        x: root.pt(root.length + (root.flushEnd ? 0 : root.r), 0).x
        y: root.pt(root.length + (root.flushEnd ? 0 : root.r), 0).y
        radiusX: root.r
        radiusY: root.r
        direction: root.turn(true)
    }
}
