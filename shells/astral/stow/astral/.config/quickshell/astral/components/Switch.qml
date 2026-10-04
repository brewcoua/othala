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
        property real knob: root.checked ? root.height - 8 : root.height - 14

        width: knob
        height: knob
        radius: knob / 2
        anchors.verticalCenter: parent.verticalCenter
        x: root.checked ? root.width - knob - 4 : 7
        color: root.checked ? Look.c.on_primary : Look.c.on_surface_dim

        Behavior on x {
            Anim {
                curve: "expressiveFastSpatial"
                duration: Look.anim.durations.expressiveFast
            }
        }

        Behavior on knob {
            Anim {
                duration: Look.anim.durations.small
            }
        }
    }

    StateLayer {
        onClicked: root.toggled(!root.checked)
    }
}
