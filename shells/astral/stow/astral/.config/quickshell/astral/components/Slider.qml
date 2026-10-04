// A Material 3 filled slider: a thick track, filled up to the value, with the
// icon riding inside the filled part. Emits `moved` rather than setting
// `value`, so `value` can stay bound to the service it shows.

import QtQuick
import qs.services

Rectangle {
    id: root

    property real value: 0
    property string icon: ""

    signal moved(real value)
    signal iconClicked

    readonly property real shown: drag.pressed ? drag.at : Math.max(0, Math.min(1, root.value))

    implicitWidth: Math.round(Theme.fontSize * 16)
    implicitHeight: Theme.iconSize + 2 * Theme.padding.normal
    radius: Math.min(root.height / 2, Theme.rounding.normal)
    color: Theme.layer(3)

    Rectangle {
        width: Math.max(root.height, root.width * root.shown)
        height: root.height
        radius: root.radius
        color: Theme.c.primary

        Behavior on width {
            enabled: !drag.pressed

            Anim {
                duration: Theme.anim.durations.small
            }
        }
    }

    MouseArea {
        id: drag

        property real at: 0

        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor

        function update(x: real): void {
            drag.at = Math.max(0, Math.min(1, x / root.width));
            root.moved(drag.at);
        }

        onPressed: event => drag.update(event.x)
        onPositionChanged: event => drag.update(event.x)
        onWheel: event => {
            root.moved(Math.max(0, Math.min(1, root.value + (event.angleDelta.y > 0 ? 0.05 : -0.05))));
            event.accepted = true;
        }
    }

    // The icon toggles mute, or whatever the owner makes of it.
    Glyph {
        anchors.left: parent.left
        anchors.leftMargin: (root.height - width) / 2
        anchors.verticalCenter: parent.verticalCenter
        text: root.icon
        fill: 1
        color: Theme.c.on_primary

        MouseArea {
            anchors.fill: parent
            anchors.margins: -Theme.padding.small
            cursorShape: Qt.PointingHandCursor
            onClicked: root.iconClicked()
        }
    }
}
