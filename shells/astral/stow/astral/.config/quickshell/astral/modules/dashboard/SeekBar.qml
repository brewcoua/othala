// caelestia's seek bar: the played part and the rest, split by a tall
// handle. A drag moves only the handle; the player seeks once, on release,
// since every seek makes some players (Spotify) buffer again. The handle
// then holds the target a moment, until the player reports it.

import QtQuick
import qs.lib.services
import qs.services
import qs.lib.components

Item {
    id: seek

    property real held: -1
    readonly property real value: seek.held >= 0 ? seek.held : Math.min(1, Players.position / Math.max(1, Players.length))
    readonly property real track: Math.round(seek.height / 3)
    readonly property real gap: Math.round(seek.height / 6)
    readonly property real inner: Math.round(seek.height / 15)

    implicitHeight: Style.padding.normal * 3
    opacity: seek.enabled ? 1 : 0.4

    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(0, handle.x - seek.gap)
        height: seek.track
        radius: height / 2
        topRightRadius: seek.inner
        bottomRightRadius: seek.inner
        color: Theme.c.primary
    }

    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        x: handle.x + handle.width + seek.gap
        width: Math.max(0, seek.width - x)
        height: seek.track
        radius: height / 2
        topLeftRadius: seek.inner
        bottomLeftRadius: seek.inner
        color: Theme.layer(3)
    }

    Rectangle {
        id: handle

        x: seek.value * (seek.width - width)
        width: Math.round(seek.height / 4.5)
        height: seek.height
        radius: width / 2
        color: Theme.c.primary

        Behavior on x {
            enabled: !area.pressed

            Anim {
                duration: Style.anim.durations.small
            }
        }
    }

    MouseArea {
        id: area

        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor

        function hold(event: var): void {
            seek.held = Math.max(0, Math.min(1, event.x / width));
        }

        onPressed: event => {
            settle.stop();
            area.hold(event);
        }
        onPositionChanged: event => area.hold(event)
        onReleased: {
            Players.seek(seek.held * Players.length);
            settle.restart();
        }
        onCanceled: seek.held = -1
    }

    Timer {
        id: settle

        interval: 1000
        onTriggered: seek.held = -1
    }
}
