// The previewed wallpaper, drawn over hyprpaper's while the switcher has a
// theme or a wallpaper selected (SPECS.md §4.2).
//
// hyprpaper still owns the wallpaper. Asking it for every selection would
// decode a full image per keypress and take the keyboard from the launcher
// each time, so the preview is a picture on the bottom layer instead: above
// hyprpaper's background, under every window, and gone again once the
// preview is dropped or the apply has caught up.
//
// Under split each screen previews its own picture, so a pick shows on the
// launcher's screen only. Under stretch the picture spans the screens'
// bounding box; the CLI's pieces also leave out the bezels and can size
// screens by their panels, which this does not.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.lib.services
import qs.services
import qs.lib.components

Variants {
    id: screens

    model: Quickshell.screens

    // Every screen's box, in the layout's coordinates.
    readonly property rect union: {
        const all = Quickshell.screens;
        if (all.length === 0)
            return Qt.rect(0, 0, 0, 0);
        const x = Math.min(...all.map(s => s.x)), y = Math.min(...all.map(s => s.y));
        return Qt.rect(x, y, Math.max(...all.map(s => s.x + s.width)) - x, Math.max(...all.map(s => s.y + s.height)) - y);
    }

    PanelWindow {
        id: win

        required property var modelData

        readonly property bool stretched: Theme.preview?.wallpaper?.mode === "stretch"
        // Under stretch the applied side is a piece, so the pictures they
        // were cut from are compared instead.
        readonly property string applied: win.stretched ? (Theme.data?.wallpaper?.path ?? "") : Theme.wallpaperOn(Theme.data, win.modelData.name)
        readonly property string previewed: win.stretched ? Theme.wallpaper : Theme.wallpaperOn(Theme.preview, win.modelData.name)
        readonly property string target: Theme.preview !== null && win.previewed !== win.applied ? win.previewed : ""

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

                x: win.stretched ? screens.union.x - win.modelData.x : 0
                y: win.stretched ? screens.union.y - win.modelData.y : 0
                width: win.stretched ? screens.union.width : parent.width
                height: win.stretched ? screens.union.height : parent.height
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                sourceSize: Qt.size(width, height)

                onStatusChanged: {
                    if (shown.status !== Image.Ready)
                        return;
                    win.loaded = true;
                    incoming.opacity = 0;
                }
            }

            Image {
                id: incoming

                x: shown.x
                y: shown.y
                width: shown.width
                height: shown.height
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
                sourceSize: Qt.size(width, height)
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
                    duration: Style.anim.durations.small
                    // `shown` takes the picture over and hides this one once
                    // it has decoded it.
                    onFinished: shown.source = incoming.source
                }
            }
        }
    }
}
