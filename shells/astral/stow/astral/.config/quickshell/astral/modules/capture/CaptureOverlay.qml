// The capture overlay: every monitor frozen as it was when Print was
// pressed (services/Capture.qml), dimmed but for what would be captured,
// with a toolbar to choose a region, a window or a whole screen, and a
// picture or a recording.
//
// A region is dragged out, then kept with Return or the tick beside it, so
// a slip can be redrawn; a window or a screen is taken on a click, the one
// under the pointer lit until then. Escape, or Print again, closes.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

Variants {
    model: Quickshell.screens

    PanelWindow {
        id: win

        required property ShellScreen modelData

        // What a click or Return would capture, in this window's
        // coordinates, and whether there is anything.
        property rect target: Qt.rect(0, 0, 0, 0)
        readonly property bool aiming: win.target.width > 0 && win.target.height > 0
        // A region being dragged, and one drawn and waiting for Return.
        property point anchor: Qt.point(0, 0)
        property bool drawn: false

        // Windows on the workspace this monitor showed when it froze,
        // floating ones first, then most recently focused first: the order
        // they stack in. Taken once per opening, not bound, so a workspace
        // switch underneath cannot light windows the frozen frame lacks.
        property var windows: []

        function snapshot(): var {
            const monitor = Hypr.monitorFor(win.screen);
            const ids = [monitor?.activeWorkspace?.id, monitor?.lastIpcObject?.specialWorkspace?.id].filter(id => id !== undefined && id !== 0);
            return Hypr.toplevels.values.map(t => t.lastIpcObject).filter(o => o?.at && ids.includes(o.workspace?.id)).sort((a, b) => (b.floating - a.floating) || (a.focusHistoryID - b.focusHistoryID)).map(o => Qt.rect(o.at[0] - win.screen.x, o.at[1] - win.screen.y, o.size[0], o.size[1]));
        }

        function aim(x: real, y: real): void {
            if (Capture.mode === "screen")
                win.target = Qt.rect(0, 0, win.width, win.height);
            else if (Capture.mode === "window")
                win.target = win.windows.find(r => x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height) ?? Qt.rect(0, 0, 0, 0);
        }

        function take(): void {
            if (!win.aiming)
                return;
            // Clipped to the monitor: a window can hang off its edge.
            const x = Math.max(0, win.target.x);
            const y = Math.max(0, win.target.y);
            const rect = Qt.rect(x, y, Math.min(win.width, win.target.x + win.target.width) - x, Math.min(win.height, win.target.y + win.target.height) - y);
            if (Capture.video)
                Capture.record(win.screen, rect, Capture.mode === "screen");
            else
                Capture.shoot(win.screen, rect, frame.implicitWidth / win.width);
        }

        function setMode(mode: string): void {
            Capture.mode = mode;
            win.drawn = false;
            win.target = Qt.rect(0, 0, 0, 0);
            win.aim(area.mouseX, area.mouseY);
        }

        screen: win.modelData
        visible: Ui.capture
        WlrLayershell.namespace: "astral-capture"
        WlrLayershell.layer: WlrLayer.Overlay
        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive
        exclusionMode: ExclusionMode.Ignore
        color: "transparent"

        anchors {
            top: true
            bottom: true
            left: true
            right: true
        }

        onVisibleChanged: {
            win.drawn = false;
            win.target = Qt.rect(0, 0, 0, 0);
            if (win.visible) {
                win.windows = win.snapshot();
                keys.forceActiveFocus();
            }
        }

        // Read afresh on each opening: the file is rewritten every time.
        Image {
            id: frame

            anchors.fill: parent
            cache: false
            source: Ui.capture ? "file://" + Capture.frame(win.screen) : ""
        }

        // The dim, in four pieces around the target.
        Item {
            anchors.fill: parent

            readonly property color dim: Theme.fade(Theme.c.base, 0.5)

            Rectangle {
                width: parent.width
                height: win.aiming ? win.target.y : parent.height
                color: parent.dim
            }

            Rectangle {
                visible: win.aiming
                y: win.target.y + win.target.height
                width: parent.width
                height: parent.height - y
                color: parent.dim
            }

            Rectangle {
                visible: win.aiming
                y: win.target.y
                width: win.target.x
                height: win.target.height
                color: parent.dim
            }

            Rectangle {
                visible: win.aiming
                x: win.target.x + win.target.width
                y: win.target.y
                width: parent.width - x
                height: win.target.height
                color: parent.dim
            }

            Rectangle {
                visible: win.aiming
                x: win.target.x - border.width
                y: win.target.y - border.width
                width: win.target.width + 2 * border.width
                height: win.target.height + 2 * border.width
                color: "transparent"
                border.width: 2
                border.color: Theme.c.primary
            }
        }

        MouseArea {
            id: area

            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Capture.mode === "region" ? Qt.CrossCursor : Qt.PointingHandCursor

            onPressed: event => {
                if (Capture.mode !== "region")
                    return;
                win.drawn = false;
                win.anchor = Qt.point(event.x, event.y);
                win.target = Qt.rect(event.x, event.y, 0, 0);
            }
            onPositionChanged: event => {
                if (Capture.mode !== "region")
                    win.aim(event.x, event.y);
                else if (area.pressed)
                    win.target = Qt.rect(Math.min(win.anchor.x, event.x), Math.min(win.anchor.y, event.y), Math.abs(event.x - win.anchor.x), Math.abs(event.y - win.anchor.y));
            }
            // Lit only while the pointer is on this monitor; a drawn region
            // stays.
            onExited: {
                if (Capture.mode !== "region")
                    win.target = Qt.rect(0, 0, 0, 0);
            }
            onReleased: {
                if (Capture.mode === "region")
                    win.drawn = win.aiming;
            }
            onClicked: {
                if (Capture.mode !== "region")
                    win.take();
            }
        }

        // Keep or redraw a drawn region, under it or, without room, above.
        Row {
            visible: win.drawn
            spacing: Theme.spacing.small
            x: Math.max(0, Math.min(win.width - width, win.target.x + win.target.width - width))
            y: win.target.y + win.target.height + Theme.spacing.small + height < toolbar.y ? win.target.y + win.target.height + Theme.spacing.small : Math.max(0, win.target.y - height - Theme.spacing.small)

            IconButton {
                icon: Icons.close
                color: Theme.layer(2)
                onClicked: {
                    win.drawn = false;
                    win.target = Qt.rect(0, 0, 0, 0);
                }
            }

            IconButton {
                icon: Icons.check
                filled: true
                onClicked: win.take()
            }
        }

        // An icon button named in a tooltip.
        component Tool: IconButton {
            id: tool

            property string tip: ""

            // Round, to sit concentric in the pill around them.
            radius: tool.height / 2

            HoverHandler {
                id: hover
            }

            Tooltip {
                text: tool.tip
                visible: hover.hovered
            }
        }

        component Divider: Rectangle {
            Layout.preferredWidth: 1
            Layout.preferredHeight: Theme.iconSize
            Layout.leftMargin: Theme.spacing.small
            Layout.rightMargin: Theme.spacing.small
            color: Theme.c.border
        }

        Rectangle {
            id: toolbar

            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: Theme.spacing.large * 2
            implicitWidth: tools.implicitWidth + 2 * Theme.padding.small
            implicitHeight: tools.implicitHeight + 2 * Theme.padding.small
            radius: Theme.rounding.full
            color: Theme.c.surface
            border.width: Math.max(1, Theme.border)
            border.color: Theme.c.border
            // Out of the way while a region is dragged near it, so one can be
            // drawn over where it sits. The drag holds the pointer, so its
            // own MouseArea never sees it come close.
            opacity: Capture.mode === "region" && area.pressed && area.mouseX > toolbar.x - toolbar.height && area.mouseX < toolbar.x + toolbar.width + toolbar.height && area.mouseY > toolbar.y - toolbar.height ? 0 : 1

            Behavior on opacity {
                Anim {
                    duration: Theme.anim.durations.small
                }
            }

            // Keeps the pointer from aiming through the bar.
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
            }

            RowLayout {
                id: tools

                anchors.centerIn: parent
                spacing: Theme.spacing.small / 2

                Tool {
                    icon: Icons.region
                    tip: "Region (1)"
                    filled: Capture.mode === "region"
                    onClicked: win.setMode("region")
                }

                Tool {
                    icon: Icons.window
                    tip: "Window (2)"
                    filled: Capture.mode === "window"
                    onClicked: win.setMode("window")
                }

                Tool {
                    icon: Icons.display
                    tip: "Screen (3)"
                    filled: Capture.mode === "screen"
                    onClicked: win.setMode("screen")
                }

                Divider {}

                Tool {
                    icon: Icons.photo
                    tip: "Screenshot (P)"
                    filled: !Capture.video
                    onClicked: Capture.video = false
                }

                Tool {
                    icon: Icons.video
                    tip: "Recording (V)"
                    filled: Capture.video
                    onClicked: Capture.video = true
                }

                Divider {
                    visible: Capture.video
                }

                Tool {
                    visible: Capture.video
                    icon: Capture.desktopAudio ? Icons.volumeHigh : Icons.volumeOff
                    tip: Capture.desktopAudio ? "Recording desktop audio" : "Not recording desktop audio"
                    filled: Capture.desktopAudio
                    onClicked: Capture.setDesktopAudio(!Capture.desktopAudio)
                }

                Tool {
                    visible: Capture.video
                    icon: Capture.mic ? Icons.mic : Icons.micOff
                    tip: Capture.mic ? "Recording the microphone" : "Not recording the microphone"
                    filled: Capture.mic
                    onClicked: Capture.setMic(!Capture.mic)
                }
            }
        }

        Item {
            id: keys

            focus: true

            Keys.onEscapePressed: Ui.closeAll()
            Keys.onReturnPressed: win.take()
            Keys.onEnterPressed: win.take()
            Keys.onPressed: event => {
                const pick = {
                    [Qt.Key_1]: () => win.setMode("region"),
                    [Qt.Key_2]: () => win.setMode("window"),
                    [Qt.Key_3]: () => win.setMode("screen"),
                    [Qt.Key_P]: () => Capture.video = false,
                    [Qt.Key_V]: () => Capture.video = true
                }[event.key];
                if (pick) {
                    pick();
                    event.accepted = true;
                }
            }
        }
    }
}
