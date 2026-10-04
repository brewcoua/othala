// The previewed wallpaper, drawn over hyprpaper's while the switcher has a
// theme or a wallpaper selected (SPECS.md §4.2).
//
// hyprpaper still owns the wallpaper. Asking it for every selection would
// decode a full image per keypress and take the keyboard from the launcher
// each time, so the preview is a picture on the bottom layer instead: above
// hyprpaper's background, under every window, and gone again once the
// preview is dropped or the apply has caught up.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

Variants {
    model: Quickshell.screens

    PanelWindow {
        id: win

        required property var modelData

        readonly property string applied: Theme.data !== null && Theme.data.wallpaper ? (Theme.data.wallpaper.path || "") : ""
        readonly property string target: Theme.preview !== null && Theme.wallpaper !== win.applied ? Theme.wallpaper : ""

        screen: win.modelData
        visible: content.opacity > 0
        color: "transparent"

        WlrLayershell.namespace: "astral-wallpaper"
        WlrLayershell.layer: WlrLayer.Bottom
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
        exclusionMode: ExclusionMode.Ignore
        mask: Region {}

        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }

        // Whether `shown` holds the picture to fade in with.
        property bool loaded: false

        // From hidden, the first picture waits until it has decoded. After
        // that, a new one fades in over the last, so moving through the list
        // never flashes the desktop underneath.
        onTargetChanged: {
            if (win.target === "")
                return;
            if (content.opacity === 0) {
                win.loaded = false;
                shown.source = "file://" + win.target;
            } else {
                incoming.source = "file://" + win.target;
            }
        }

        Item {
            id: content

            anchors.fill: parent
            opacity: win.target !== "" && win.loaded ? 1 : 0

            Behavior on opacity {
                Anim {}
            }

            Image {
                id: shown

                anchors.fill: parent
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                sourceSize: Qt.size(win.width, win.height)

                onStatusChanged: {
                    if (shown.status !== Image.Ready)
                        return;
                    win.loaded = true;
                    incoming.opacity = 0;
                }
            }

            Image {
                id: incoming

                anchors.fill: parent
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                sourceSize: Qt.size(win.width, win.height)
                opacity: 0

                onStatusChanged: {
                    if (incoming.status === Image.Ready)
                        fade.restart();
                }

                NumberAnimation on opacity {
                    id: fade

                    running: false
                    from: 0
                    to: 1
                    duration: Theme.anim.durations.small
                    // `shown` takes the picture over and hides this one once
                    // it has decoded it.
                    onFinished: shown.source = incoming.source
                }
            }
        }
    }
}
