// A Material 3 filled slider: a thick track, filled up to the value, with the
// icon riding inside the filled part. Emits `moved` rather than setting
// `value`, so `value` can stay bound to the service it shows. `vertical`
// fills from the bottom up, with the icon at the bottom.

import QtQuick
import qs.services

Rectangle {
    id: root

    property real value: 0
    property string icon: ""
    property bool vertical: false

    signal moved(real value)
    signal iconClicked

    readonly property real shown: drag.pressed ? drag.at : Math.max(0, Math.min(1, root.value))

    readonly property real thickness: root.vertical ? root.width : root.height
    readonly property real length: root.vertical ? root.height : root.width

    implicitWidth: root.vertical ? Theme.iconSize + 2 * Theme.padding.normal : Math.round(Theme.fontSize * 16)
    implicitHeight: root.vertical ? Math.round(Theme.fontSize * 12) : Theme.iconSize + 2 * Theme.padding.normal
    radius: Math.min(root.thickness / 2, Theme.rounding.normal)
    color: Theme.layer(3)

    Rectangle {
        readonly property real filled: Math.max(root.thickness, root.length * root.shown)

        anchors.left: parent.left
        anchors.bottom: parent.bottom
        width: root.vertical ? root.thickness : filled
        height: root.vertical ? filled : root.thickness
        radius: root.radius
        color: Theme.c.primary

        Behavior on width {
            enabled: !drag.pressed && !root.vertical

            Anim {
                duration: Theme.anim.durations.small
            }
        }

        Behavior on height {
            enabled: !drag.pressed && root.vertical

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

        function update(event: var): void {
            const at = root.vertical ? 1 - event.y / root.height : event.x / root.width;
            drag.at = Math.max(0, Math.min(1, at));
            root.moved(drag.at);
        }

        onPressed: event => drag.update(event)
        onPositionChanged: event => drag.update(event)
        onWheel: event => {
            root.moved(Math.max(0, Math.min(1, root.value + (event.angleDelta.y > 0 ? 0.05 : -0.05))));
            event.accepted = true;
        }
    }

    // The icon toggles mute, or whatever the owner makes of it.
    Glyph {
        x: root.vertical ? (root.width - width) / 2 : (root.height - width) / 2
        y: root.vertical ? root.height - height - (root.width - height) / 2 : (root.height - height) / 2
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
