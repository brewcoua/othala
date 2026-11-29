// A Material 3 switch. `checked` stays bound to its owner; a click emits
// `toggled` with the state asked for.

import QtQuick
import qs.lib.services
import qs.services

Rectangle {
    id: root

    property bool checked: false

    signal toggled(bool on)

    implicitWidth: Math.round(Style.iconSize * 2.4)
    implicitHeight: Math.round(Style.iconSize * 1.4)
    radius: height / 2
    color: root.checked ? Theme.c.primary : Theme.layer(3)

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
        color: root.checked ? Theme.c.on_primary : Theme.c.on_surface_dim

        Behavior on x {
            Anim {
                curve: "expressiveFastSpatial"
                duration: Style.anim.durations.expressiveFast
            }
        }

        Behavior on knob {
            Anim {
                duration: Style.anim.durations.small
            }
        }
    }

    StateLayer {
        onClicked: root.toggled(!root.checked)
    }
}
