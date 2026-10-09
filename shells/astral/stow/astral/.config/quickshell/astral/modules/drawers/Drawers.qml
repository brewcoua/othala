// The frame: a border around every screen, the bar as its widest side, and
// the panels that slide out of it.
//
// One full-screen window per monitor draws all of it. Its input mask is the
// frame plus whichever panels are open, so the desktop inside stays
// clickable, and it reserves no space itself — Exclusions does. Frame and
// panel backgrounds are one Shape inside one layer, given the theme's opacity
// as a whole: drawn separately, a panel's flare would double the alpha where
// it overlaps the frame.

import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import Quickshell
import Quickshell.Hyprland
import Quickshell.Wayland
import qs.lib
import qs.lib.services
import qs.services
import qs.components
import qs.modules.bar
import qs.modules.clipboard
import qs.modules.dashboard
import qs.modules.displays
import qs.modules.launcher
import qs.modules.notifications
import qs.modules.osd

Variants {
    model: Quickshell.screens

    Scope {
        id: scope

        required property ShellScreen modelData

        Exclusions {
            screen: scope.modelData
        }

        // Opens `panel` when the pointer arrives, if nothing else is open.
        // Like every panel, it then stays until a click outside, Escape or
        // its key closes it: leaving with the pointer does not.
        component HoverZone: MouseArea {
            id: zone

            property string panel: ""

            hoverEnabled: true

            onEntered: {
                if (!Ui.anyOpen)
                    Ui.show(zone.panel);
            }
        }

        PanelWindow {
            id: win

            // Panels open on the monitor that has focus, not on every one.
            readonly property bool focused: Hyprland.focusedMonitor === Hyprland.monitorFor(win.screen)
            readonly property bool centreOpen: Ui.centre && win.focused
            readonly property bool dashboardOpen: Ui.dashboard && win.focused
            readonly property bool launcherOpen: Ui.launcher && win.focused
            // The bar's popout, on the monitor of the bar item it hangs from,
            // or on the focused one when a key opened it.
            readonly property bool popoutOpen: Ui.popout !== "" && (Ui.popoutItem ? Ui.popoutItem.QsWindow.window === win : win.focused)
            // The clipboard history, on the monitor under the pointer.
            readonly property bool clipboardOpen: Ui.clipboard && Ui.clipboardAt.x >= win.screen.x && Ui.clipboardAt.x < win.screen.x + win.screen.width && Ui.clipboardAt.y >= win.screen.y && Ui.clipboardAt.y < win.screen.y + win.screen.height
            readonly property bool displaysOpen: Ui.displays && win.focused
            readonly property bool anyOpen: win.centreOpen || win.dashboardOpen || win.launcherOpen || win.popoutOpen || win.clipboardOpen || win.displaysOpen

            onPopoutOpenChanged: {
                win.followPopout();
                if (win.popoutOpen)
                    popoutPanel.forceActiveFocus();
            }

            // Takes on what Ui says only while open, so the popout keeps its
            // content and place as it slides shut. Without a bar item it sits
            // at the foot of the edge.
            function followPopout(): void {
                if (!win.popoutOpen)
                    return;
                const item = Ui.popoutItem;
                popoutPanel.name = Ui.popout;
                popoutPanel.about = Ui.popoutData;
                popout.centre = item ? item.mapToItem(null, 0, item.height / 2).y : win.height;
            }
            // Toasts make way for the centre, which hangs where they do.
            readonly property bool toastsOpen: Notifs.hasPopups && win.focused && !Ui.centre
            // The sliders are not one of Ui's panels: they show for a moment
            // after a volume or brightness change, beside whatever else is
            // open, stay while the pointer is on them, and never take the
            // keyboard.
            readonly property bool osdOpen: osd.hovered || (osdPulse.running && win.focused)

            readonly property rect inner: Qt.rect(Style.edge("left", scope.modelData), Style.edge("top", scope.modelData), win.width - Style.edge("left", scope.modelData) - Style.edge("right", scope.modelData), win.height - Style.edge("top", scope.modelData) - Style.edge("bottom", scope.modelData))

            screen: scope.modelData
            WlrLayershell.namespace: "astral-drawers"
            // OnDemand, not Exclusive: with Exclusive, Hyprland 0.56 clears
            // the focus grab below the moment a panel opens, which closed it
            // again mid-animation.
            WlrLayershell.keyboardFocus: win.anyOpen && !refocus.running ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"

            anchors {
                top: true
                bottom: true
                left: true
                right: true
            }

            // Everything but the inner area, then the open panels back in.
            mask: Region {
                x: win.inner.x
                y: win.inner.y
                width: win.inner.width
                height: win.inner.height
                intersection: Intersection.Xor

                Region {
                    item: centre
                    intersection: Intersection.Subtract
                }

                Region {
                    item: dashboard
                    intersection: Intersection.Subtract
                }

                Region {
                    item: launcher
                    intersection: Intersection.Subtract
                }

                Region {
                    item: toasts
                    intersection: Intersection.Subtract
                }

                Region {
                    item: osd
                    intersection: Intersection.Subtract
                }

                Region {
                    item: popout
                    intersection: Intersection.Subtract
                }

                Region {
                    item: clipboard
                    intersection: Intersection.Subtract
                }

                Region {
                    item: scrim
                    intersection: Intersection.Subtract
                }

                Region {
                    item: cardHit
                    intersection: Intersection.Subtract
                }
            }

            onCentreOpenChanged: {
                if (win.centreOpen)
                    centrePanel.forceActiveFocus();
            }

            onDashboardOpenChanged: {
                if (win.dashboardOpen)
                    dashboardPanel.forceActiveFocus();
            }

            onDisplaysOpenChanged: {
                if (win.displaysOpen)
                    displaysPanel.forceActiveFocus();
            }

            onLauncherOpenChanged: {
                if (win.launcherOpen)
                    launcherPanel.forceActiveFocus();
            }

            // Placed once per opening, so it stays put as it fades out.
            onClipboardOpenChanged: {
                if (!win.clipboardOpen)
                    return;
                clipboard.at = Qt.point(Ui.clipboardAt.x - win.screen.x, Ui.clipboardAt.y - win.screen.y);
                clipboardPanel.forceActiveFocus();
            }

            // Setting a wallpaper in hyprpaper takes the keyboard from this
            // layer, and an apply from the launcher sets one. A moment at
            // None and back to OnDemand is how it was granted in the first
            // place, so that is how it comes back.
            Timer {
                id: refocus

                interval: 100
                onTriggered: launcherPanel.forceActiveFocus()
            }

            Connections {
                target: Othala

                function onBusyChanged(): void {
                    if (!Othala.busy && win.launcherOpen)
                        refocus.restart();
                }
            }

            // A click anywhere outside this window closes what it has open.
            HyprlandFocusGrab {
                windows: [win]
                active: win.anyOpen
                onCleared: Ui.closeAll()
            }

            Item {
                anchors.fill: parent
                opacity: Theme.alpha
                layer.enabled: true
                layer.effect: MultiEffect {
                    shadowEnabled: true
                    blurMax: 15
                    shadowColor: Theme.fade(Theme.c.base, 0.7)
                }

                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        fillColor: Theme.c.surface
                        strokeWidth: -1
                        fillRule: ShapePath.OddEvenFill

                        PathRectangle {
                            width: win.width
                            height: win.height
                        }
                        PathRectangle {
                            x: win.inner.x
                            y: win.inner.y
                            width: win.inner.width
                            height: win.inner.height
                            radius: Style.rounding.large
                        }
                    }

                    DrawerShape {
                        drawer: centre
                    }

                    DrawerShape {
                        drawer: dashboard
                    }

                    DrawerShape {
                        drawer: launcher
                    }

                    DrawerShape {
                        drawer: toasts
                    }

                    DrawerShape {
                        drawer: osd
                    }

                    DrawerShape {
                        drawer: popout
                    }
                }

                // The clipboard history floats free of the edges, so its
                // background is a plain rounded panel.
                Rectangle {
                    x: clipboard.x
                    y: clipboard.y
                    width: clipboard.width
                    height: clipboard.height
                    opacity: clipboard.opacity
                    visible: clipboard.visible
                    radius: Style.rounding.large
                    color: Theme.c.surface
                }
            }

            // Pushing the pointer to the middle of the top edge opens the
            // dashboard, the one panel that opens without a click. Declared
            // before the bar, so the bar's modules, drawn above, keep their
            // clicks.
            HoverZone {
                x: win.inner.x + win.inner.width / 3
                y: 0
                width: win.inner.width / 3
                height: win.inner.y
                panel: "dashboard"
            }

            Connections {
                target: Ui

                function onPopoutItemChanged(): void {
                    win.followPopout();
                }
            }

            Timer {
                id: osdPulse

                interval: 2000
            }

            Connections {
                target: Audio

                function onChanged(): void {
                    osdPulse.restart();
                }
            }

            Connections {
                target: Brightness

                function onChanged(): void {
                    osdPulse.restart();
                }
            }

            // Under `layout.bar_screens = "primary"` the other monitors keep
            // only the frame; their popout, opened by a key, still hangs there.
            Bar {
                visible: Theme.hasBar(scope.modelData)
                width: Style.barSize
                height: win.height
            }

            Drawer {
                id: dashboard

                edge: "top"
                open: win.dashboardOpen
                contentWidth: dashboardPanel.implicitWidth
                contentHeight: dashboardPanel.implicitHeight

                anchors.horizontalCenter: parent.horizontalCenter
                anchors.horizontalCenterOffset: (Style.edge("left", scope.modelData) - Style.edge("right", scope.modelData)) / 2
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                Dashboard {
                    id: dashboardPanel

                    anchors.fill: parent
                    shown: win.dashboardOpen
                }
            }

            Drawer {
                id: centre

                edge: "right"
                flushStart: true
                open: win.centreOpen
                contentWidth: Math.min(centrePanel.implicitWidth, Math.round(win.width / 3))
                contentHeight: centrePanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Style.edge("right", scope.modelData)
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                Centre {
                    id: centrePanel

                    anchors.fill: parent
                    maxHeight: Math.round(win.inner.height * 0.7)
                }
            }

            Drawer {
                id: toasts

                edge: "right"
                flushStart: true
                open: win.toastsOpen
                contentWidth: Math.min(toastsPanel.implicitWidth, Math.round(win.width / 3))
                contentHeight: toastsPanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Style.edge("right", scope.modelData)
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                Toasts {
                    id: toastsPanel

                    anchors.fill: parent
                }
            }

            Drawer {
                id: osd

                edge: "right"
                open: win.osdOpen
                contentWidth: osdPanel.implicitWidth
                contentHeight: osdPanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Style.edge("right", scope.modelData)
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: (Style.edge("top", scope.modelData) - Style.edge("bottom", scope.modelData)) / 2

                Sliders {
                    id: osdPanel
                }
            }

            // Level with the bar item it belongs to, kept inside the frame;
            // within a radius of the top or bottom it sits in that corner
            // instead, flaring into the frame there. Placed by the content's
            // final height, not the animated one, so position and size move
            // together instead of y chasing a target.
            Drawer {
                id: popout

                property real centre: 0
                readonly property real first: win.inner.y
                readonly property real last: win.inner.y + win.inner.height - popoutPanel.implicitHeight
                readonly property real wanted: popout.centre - popoutPanel.implicitHeight / 2

                edge: "left"
                flushStart: popout.wanted < popout.first + Style.rounding.large
                flushEnd: !popout.flushStart && popout.wanted > popout.last - Style.rounding.large
                open: win.popoutOpen
                contentWidth: popoutPanel.implicitWidth
                contentHeight: popoutPanel.implicitHeight

                anchors.left: parent.left
                anchors.leftMargin: Style.edge("left", scope.modelData)
                y: popout.flushStart ? popout.first : popout.flushEnd ? popout.last : popout.wanted

                Behavior on y {
                    enabled: popout.visible

                    Anim {}
                }

                Behavior on contentHeight {
                    Anim {}
                }

                Popouts {
                    id: popoutPanel

                    anchors.fill: parent
                    shown: win.popoutOpen
                    maxHeight: Math.round(win.inner.height * 0.7)
                }
            }

            // Below and right of the pointer, or above and left of it where
            // there is no room, and always inside the frame.
            Item {
                id: clipboard

                property point at: Qt.point(0, 0)
                readonly property real panelWidth: clipboardPanel.implicitWidth
                readonly property real panelHeight: clipboardPanel.implicitHeight

                x: Math.max(win.inner.x, Math.min(clipboard.at.x + clipboard.panelWidth > win.inner.x + win.inner.width ? clipboard.at.x - clipboard.panelWidth : clipboard.at.x, win.inner.x + win.inner.width - clipboard.panelWidth))
                y: Math.max(win.inner.y, Math.min(clipboard.at.y + clipboard.panelHeight > win.inner.y + win.inner.height ? clipboard.at.y - clipboard.panelHeight : clipboard.at.y, win.inner.y + win.inner.height - clipboard.panelHeight))
                // No size while shut, so the input mask lets clicks through.
                width: clipboard.visible ? clipboard.panelWidth : 0
                height: clipboard.visible ? clipboard.panelHeight : 0
                opacity: win.clipboardOpen ? 1 : 0
                visible: clipboard.opacity > 0

                Behavior on opacity {
                    Anim {
                        duration: Style.anim.durations.small
                    }
                }

                ClipboardPanel {
                    id: clipboardPanel

                    anchors.fill: parent
                    shown: win.clipboardOpen
                }
            }

            Drawer {
                id: launcher

                edge: "bottom"
                open: win.launcherOpen
                contentWidth: launcherPanel.implicitWidth
                contentHeight: launcherPanel.implicitHeight

                anchors.horizontalCenter: parent.horizontalCenter
                anchors.horizontalCenterOffset: (Style.edge("left", scope.modelData) - Style.edge("right", scope.modelData)) / 2
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Style.edge("bottom", scope.modelData)

                Launcher {
                    id: launcherPanel

                    anchors.fill: parent
                    shown: win.launcherOpen
                }
            }

            // The displays settings light up the frame of the monitor they
            // have selected, so the one on the desk is plain to see.
            Rectangle {
                x: win.inner.x
                y: win.inner.y
                width: win.inner.width
                height: win.inner.height
                radius: Style.rounding.large
                color: "transparent"
                border.width: 3
                border.color: Theme.c.primary
                visible: Ui.displays && Monitors.selected === scope.modelData.name
            }

            ScreenCard {
                id: card

                output: scope.modelData.name
                hostsSettings: win.displaysOpen
                anchors.centerIn: parent
            }

            // Keep and Revert take clicks; the rest of the card does not
            // need to.
            Item {
                id: cardHit

                x: card.x
                y: card.y
                width: card.visible && Monitors.confirming ? card.width : 0
                height: card.visible && Monitors.confirming ? card.height : 0
            }

            // The displays settings are a modal: the screen dims behind
            // them, and a click on it closes them.
            Rectangle {
                id: scrim

                width: win.displaysOpen ? win.width : 0
                height: win.displaysOpen ? win.height : 0
                color: "black"
                opacity: win.displaysOpen ? 0.4 : 0
                visible: scrim.opacity > 0

                Behavior on opacity {
                    Anim {
                        duration: Style.anim.durations.small
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    onClicked: Ui.closeAll()
                }
            }

            Rectangle {
                id: displays

                x: win.inner.x + (win.inner.width - displays.width) / 2
                y: win.inner.y + (win.inner.height - displays.height) / 2
                width: Math.min(displaysPanel.implicitWidth, win.inner.width * 0.92)
                height: Math.min(displaysPanel.implicitHeight, win.inner.height * 0.92)
                radius: Style.rounding.large
                color: Theme.c.surface
                clip: true
                opacity: win.displaysOpen ? 1 : 0
                visible: displays.opacity > 0

                Behavior on opacity {
                    Anim {
                        duration: Style.anim.durations.small
                    }
                }

                // Clicks on the panel stay on the panel, not the scrim.
                MouseArea {
                    anchors.fill: parent
                }

                DisplaysPanel {
                    id: displaysPanel

                    anchors.fill: parent
                    shown: win.displaysOpen
                    maxHeight: win.inner.height * 0.92
                }
            }
        }
    }
}
