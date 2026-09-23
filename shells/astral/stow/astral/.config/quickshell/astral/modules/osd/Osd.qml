// Volume and brightness feedback.
//
// Shown when either changes, from the keyboard or from the bar, and gone
// again a moment later. It is deliberately the same widget for both: two
// overlays that can appear in the same corner at the same time is a bug
// waiting for someone to hold two keys down.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

PanelWindow {
    id: root

    // Which reading to show. Empty means nothing is showing.
    property string mode: ""

    readonly property real level: root.mode === "volume" ? Audio.volume : (Brightness.percent / 100)

    visible: root.mode !== ""

    WlrLayershell.namespace: "astral-osd"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    color: "transparent"
    exclusionMode: ExclusionMode.Ignore

    anchors {
        bottom: Look.barAnchor !== "bottom"
        top: Look.barAnchor === "bottom"
    }

    margins {
        top: Math.round(Look.barSize * 2)
        bottom: Math.round(Look.barSize * 2)
    }

    implicitWidth: Math.round(Look.fontSize * 24)
    implicitHeight: Math.round(Look.fontSize * 3.4)

    function show(which: string): void {
        root.mode = which;
        life.restart();
    }

    Timer {
        id: life

        interval: 1500
        onTriggered: root.mode = ""
    }

    Connections {
        target: Audio

        function onChanged(): void {
            root.show("volume");
        }
    }

    Connections {
        target: Brightness

        function onChanged(): void {
            root.show("brightness");
        }
    }

    Rectangle {
        anchors.fill: parent
        color: Look.fade(Look.c.surface, Look.alpha)
        radius: Look.radius
        border.width: Look.border
        border.color: Look.c.border

        Glyph {
            id: symbol

            anchors.left: parent.left
            anchors.leftMargin: Look.pad * 2
            anchors.verticalCenter: parent.verticalCenter

            text: root.mode === "volume" ? Icons.volume(Audio.volume, Audio.muted) : Icons.brightness
            color: Look.c.primary
        }

        Rectangle {
            id: track

            anchors.left: symbol.right
            anchors.leftMargin: Look.pad * 2
            anchors.right: readout.left
            anchors.rightMargin: Look.pad * 2
            anchors.verticalCenter: parent.verticalCenter

            height: Math.max(4, Math.round(Look.fontSize / 3))
            radius: track.height
            color: Look.c.overlay

            Rectangle {
                width: Math.round(track.width * Math.max(0, Math.min(1, root.level)))
                height: track.height
                radius: track.radius
                color: Look.c.primary

                Behavior on width {
                    NumberAnimation {
                        duration: 100
                    }
                }
            }
        }

        StyledText {
            id: readout

            anchors.right: parent.right
            anchors.rightMargin: Look.pad * 2
            anchors.verticalCenter: parent.verticalCenter

            text: Math.round(root.level * 100) + "%"
            color: Look.c.on_surface_dim
        }
    }
}
