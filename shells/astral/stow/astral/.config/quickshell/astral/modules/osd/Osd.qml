// Volume and brightness feedback over the lock screen.
//
// Unlocked, the frame's slider drawer (Drawers.qml, Sliders.qml) shows every
// change. Locked, the frame is hidden, so this vertical meter slides in beside
// the right edge instead and slides out a moment later. One widget for both
// readings: two overlays that can appear in the same place at the same time
// is a bug waiting for someone to hold two keys down.
//
// Its own window rather than a drawer of the frame, because it is the one
// surface that has to show over the lock screen (`astral-osd` is
// `above_lock` in profile.json).

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.lib.services
import qs.services
import qs.lib.components

PanelWindow {
    id: root

    // Which reading to show. Empty means nothing is showing.
    property string mode: ""

    readonly property real level: Math.max(0, Math.min(1, root.mode === "brightness" ? Brightness.percent / 100 : Audio.volume))

    // Kept up while the pill slides out. Not `pill.x < root.width`: the
    // window's width depends on its visibility, which made a binding loop.
    visible: root.mode !== "" || leaving.running

    WlrLayershell.namespace: "astral-osd"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    anchors.right: true
    margins.right: Style.inset("right", root.screen)

    // Shown, not touched: clicks go through to whatever is underneath.
    mask: Region {}

    implicitWidth: Style.iconSize + 2 * Style.padding.normal + Style.spacing.normal
    implicitHeight: Math.round(Theme.fontSize * 16)

    function show(which: string): void {
        if (!Session.locked)
            return;
        root.mode = which;
        life.restart();
    }

    Timer {
        id: life

        interval: 1500
        onTriggered: {
            root.mode = "";
            leaving.restart();
        }
    }

    Timer {
        id: leaving

        interval: Style.anim.durations.normal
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
        id: pill

        width: root.width - Style.spacing.normal
        height: root.height
        x: root.mode !== "" ? Style.spacing.normal : root.width
        radius: Style.rounding.full
        color: Theme.fade(Theme.c.surface, Theme.alpha)

        Behavior on x {
            Anim {
                curve: "emphasized"
            }
        }

        Rectangle {
            id: track

            anchors.fill: parent
            anchors.margins: Style.padding.small
            radius: Style.rounding.full
            color: Theme.layer(3)

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: Math.max(track.width, track.height * root.level)
                radius: track.radius
                color: Theme.c.primary

                Behavior on height {
                    Anim {
                        duration: Style.anim.durations.small
                    }
                }
            }

            Glyph {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: parent.bottom
                anchors.bottomMargin: (track.width - height) / 2
                text: root.mode === "brightness" ? Icons.brightness : Icons.volume(Audio.volume, Audio.muted)
                fill: 1
                color: Theme.c.on_primary
            }
        }
    }
}
