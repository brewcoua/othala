// A Material 3 filled slider: a thick track, filled up to the value, with the
// icon riding inside the filled part. Emits `moved` rather than setting
// `value`, so `value` can stay bound to the service it shows. `vertical`
// fills from the bottom up, with the icon at the bottom. `released` follows a
// drag's last `moved`, or the wheel once it rests, so an owner that writes
// somewhere costly can write once per gesture. `steps` above zero
// makes it choose among `steps + 1` stops, marked on the track, with the
// fill's end resting just past the chosen one.

import QtQuick
import qs.lib.services
import qs.services

Rectangle {
    id: root

    property real value: 0
    property string icon: ""
    property bool vertical: false
    property int steps: 0

    signal moved(real value)
    signal released
    signal iconClicked

    readonly property real shown: drag.pressed ? drag.at : Math.max(0, Math.min(1, root.value))
    // A stepped slider's stops run from the icon's centre to the far end's
    // matching point, so the first stop is the icon itself.
    readonly property real travel: root.length - root.thickness

    readonly property real thickness: root.vertical ? root.width : root.height
    readonly property real length: root.vertical ? root.height : root.width

    implicitWidth: root.vertical ? Style.iconSize + 2 * Style.padding.normal : Math.round(Theme.fontSize * 16)
    implicitHeight: root.vertical ? Math.round(Theme.fontSize * 12) : Style.iconSize + 2 * Style.padding.normal
    radius: Math.min(root.thickness / 2, Style.rounding.normal)
    color: Theme.layer(3)

    Rectangle {
        readonly property real filled: root.steps > 0 ? root.thickness + root.travel * root.shown : Math.max(root.thickness, root.length * root.shown)

        anchors.left: parent.left
        anchors.bottom: parent.bottom
        width: root.vertical ? root.thickness : filled
        height: root.vertical ? filled : root.thickness
        radius: root.radius
        color: Theme.c.primary

        Behavior on width {
            enabled: !drag.pressed && !root.vertical

            Anim {
                duration: Style.anim.durations.small
            }
        }

        Behavior on height {
            enabled: !drag.pressed && root.vertical

            Anim {
                duration: Style.anim.durations.small
            }
        }
    }

    MouseArea {
        id: drag

        property real at: 0

        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor

        function update(event: var): void {
            const pos = root.vertical ? root.height - event.y : event.x;
            const at = Math.max(0, Math.min(1, root.steps > 0 ? (pos - root.thickness / 2) / root.travel : pos / root.length));
            drag.at = root.steps > 0 ? Math.round(at * root.steps) / root.steps : at;
            root.moved(drag.at);
        }

        onPressed: event => drag.update(event)
        onPositionChanged: event => drag.update(event)
        onReleased: root.released()
        onWheel: event => {
            const step = root.steps > 0 ? 1 / root.steps : 0.05;
            root.moved(Math.max(0, Math.min(1, root.value + (event.angleDelta.y > 0 ? step : -step))));
            wheelRest.restart();
            event.accepted = true;
        }
    }

    // The wheel has no release: a pause in it stands for one.
    Timer {
        id: wheelRest

        interval: 400
        onTriggered: root.released()
    }

    // The stops past the icon, inked to read on the fill or the track.
    Repeater {
        model: root.steps

        Rectangle {
            required property int index

            readonly property real stop: (index + 1) / root.steps
            readonly property real centre: root.thickness / 2 + root.travel * stop

            x: root.vertical ? (root.width - width) / 2 : centre - width / 2
            y: root.vertical ? root.height - centre - height / 2 : (root.height - height) / 2
            width: Style.padding.small
            height: width
            radius: width / 2
            color: root.shown >= stop ? Theme.c.on_primary : Theme.c.on_surface_dim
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
            anchors.margins: -Style.padding.small
            cursorShape: Qt.PointingHandCursor
            onClicked: root.iconClicked()
        }
    }
}
