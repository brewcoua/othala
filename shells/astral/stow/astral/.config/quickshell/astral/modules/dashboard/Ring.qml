// A load as a ring, filled clockwise from the top. The fill turns amber,
// then red, with the worse of load and heat. Children sit in the middle.

import QtQuick
import QtQuick.Shapes
import qs.services
import qs.components

Item {
    id: root

    property real value: 0
    // Degrees Celsius; 0 for none.
    property real temp: 0
    property real size: Math.round(Theme.fontSize * 4.5)
    property real thickness: Math.round(Theme.fontSize * 0.55)

    default property alias content: middle.data

    // Heat counts from 50 °C, and 90 °C is as bad as full load.
    readonly property real strain: Math.max(root.value, root.temp > 0 ? (root.temp - 50) / 40 : 0)
    readonly property color tint: root.strain < 0.6 ? Theme.c.primary : (root.strain < 0.85 ? Theme.c.warning : Theme.c.error)
    property real shown: Math.max(0, Math.min(1, root.value))

    Behavior on shown {
        Anim {}
    }

    implicitWidth: root.size
    implicitHeight: root.size

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: Theme.layer(3)
            strokeWidth: root.thickness
            fillColor: "transparent"

            PathAngleArc {
                centerX: root.width / 2
                centerY: root.height / 2
                radiusX: (root.width - root.thickness) / 2
                radiusY: radiusX
                startAngle: -90
                sweepAngle: 360
            }
        }

        ShapePath {
            strokeColor: root.tint
            strokeWidth: root.thickness
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap

            PathAngleArc {
                centerX: root.width / 2
                centerY: root.height / 2
                radiusX: (root.width - root.thickness) / 2
                radiusY: radiusX
                startAngle: -90
                sweepAngle: 360 * root.shown
            }
        }
    }

    Item {
        id: middle

        anchors.fill: parent
    }
}
