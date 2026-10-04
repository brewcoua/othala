// A line over the last minute, scaled to `max`, newest at the right edge.
// Two series are two Graphs on top of each other.

import QtQuick
import QtQuick.Shapes
import qs.services

Shape {
    id: graph

    property var values: []
    property real max: 1
    property color color: Theme.c.primary

    preferredRendererType: Shape.CurveRenderer

    ShapePath {
        strokeColor: graph.color
        strokeWidth: 2
        fillColor: "transparent"
        capStyle: ShapePath.RoundCap
        joinStyle: ShapePath.RoundJoin

        PathPolyline {
            path: graph.values.map((v, i) => Qt.point(graph.width * (1 - (graph.values.length - 1 - i) / (SysStats.historyLength - 1)), graph.height * (1 - Math.min(1, v / Math.max(graph.max, 1e-9)))))
        }
    }
}
