// A Material 3 switch. `checked` stays bound to its owner; a click emits
// `toggled` with the state asked for.

import QtQuick
import qs.services

Rectangle {
    id: root

    property bool checked: false

    signal toggled(bool on)

    implicitWidth: Math.round(Look.iconSize * 2.4)
    implicitHeight: Math.round(Look.iconSize * 1.4)
    radius: height / 2
    color: root.checked ? Look.c.primary : Look.layer(3)

    Behavior on color {
        CAnim {}
    }

    Rectangle {
        readonly property real size: root.checked ? root.height - 8 : root.height - 14

        width: size
        height: size
        radius: size / 2
        anchors.verticalCenter: parent.verticalCenter
        x: root.checked ? root.width - size - 4 : 7
        color: root.checked ? Look.c.on_primary : Look.c.on_surface_dim

        Behavior on x {
            Anim {
                curve: "expressiveFastSpatial"
                duration: Look.anim.durations.expressiveFast
            }
        }

        Behavior on size {
            Anim {
                duration: Look.anim.durations.small
            }
        }
    }

    StateLayer {
        onClicked: root.toggled(!root.checked)
    }
}
