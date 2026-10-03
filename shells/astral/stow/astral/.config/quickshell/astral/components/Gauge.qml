// A ring that fills clockwise from the top, with a label in the middle.

import QtQuick
import QtQuick.Shapes
import qs.services

Item {
    id: root

    property real value: 0
    property string icon: ""
    property string label: ""
    property real thickness: Math.max(4, Math.round(root.width / 12))

    implicitWidth: Math.round(Look.fontSize * 7)
    implicitHeight: root.implicitWidth

    property real shown: Math.max(0, Math.min(1, root.value))

    Behavior on shown {
        Anim {}
    }

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            fillColor: "transparent"
            strokeColor: Look.layer(3)
            strokeWidth: root.thickness
            capStyle: ShapePath.RoundCap

            PathAngleArc {
                centerX: root.width / 2
                centerY: root.height / 2
                radiusX: (root.width - root.thickness) / 2
                radiusY: (root.height - root.thickness) / 2
                startAngle: -90
                sweepAngle: 360
            }
        }

        ShapePath {
            fillColor: "transparent"
            strokeColor: Look.c.primary
            strokeWidth: root.thickness
            capStyle: ShapePath.RoundCap

            PathAngleArc {
                centerX: root.width / 2
                centerY: root.height / 2
                radiusX: (root.width - root.thickness) / 2
                radiusY: (root.height - root.thickness) / 2
                startAngle: -90
                sweepAngle: 360 * root.shown
            }
        }
    }

    Column {
        anchors.centerIn: parent

        Glyph {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.icon
            color: Look.c.primary
        }

        StyledText {
            anchors.horizontalCenter: parent.horizontalCenter
            text: root.label
            font.pixelSize: Look.fontSizes.small
            color: Look.c.on_surface_dim
        }
    }
}
