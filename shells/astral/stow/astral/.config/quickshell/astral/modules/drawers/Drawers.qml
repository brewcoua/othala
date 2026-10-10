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
import qs.lib.services
import qs.services
import qs.lib.components
import qs.modules.bar
import qs.modules.clipboard
import qs.modules.dashboard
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
            readonly property bool anyOpen: win.centreOpen || win.dashboardOpen || win.launcherOpen || win.popoutOpen || win.clipboardOpen

            onPopoutOpenChanged: {
                win.followPopout();
                if (win.popoutOpen)
                    popoutPanel.forceActiveFocus();
            }

            // Takes on what Ui says only while open, so the popout keeps its
            // content and place as it slides shut. Without a bar item it sits
            // at the far end of the edge.
            function followPopout(): void {
                if (!win.popoutOpen)
                    return;
                const item = Ui.popoutItem;
                popoutPanel.name = Ui.popout;
                popoutPanel.about = Ui.popoutData;
                const at = item ? item.mapToItem(null, item.width / 2, item.height / 2) : null;
                popout.centre = popout.vertical ? (at ? at.y : win.height) : (at ? at.x : win.width);
            }
            // The side the centre, toasts and sliders hang from: the right,
            // unless the bar or the short bar is there, where they would grow
            // out of the same edge as its popouts and cover them.
            readonly property string side: Style.edge === "right" || Theme.miniEdge(scope.modelData) === "right" ? "left" : "right"
            // The edge of this screen's bar, which its popouts hang from.
            readonly property string barEdge: Theme.miniEdge(scope.modelData) || Style.edge

            // Toasts make way for the centre, which hangs where they do.
            readonly property bool toastsOpen: Notifs.hasPopups && win.focused && !Ui.centre
            // The sliders are not one of Ui's panels: they show for a moment
            // after a volume or brightness change, beside whatever else is
            // open, stay while the pointer is on them, and never take the
            // keyboard.
            readonly property bool osdOpen: osd.hovered || (osdPulse.running && win.focused)

            readonly property rect inner: Qt.rect(Style.inset("left", scope.modelData), Style.inset("top", scope.modelData), win.width - Style.inset("left", scope.modelData) - Style.inset("right", scope.modelData), win.height - Style.inset("top", scope.modelData) - Style.inset("bottom", scope.modelData))

            screen: scope.modelData
            WlrLayershell.namespace: "astral-drawers"
            // OnDemand, not Exclusive: with Exclusive, Hyprland 0.56 clears
            // the focus grab below the moment a panel opens, which closed it
            // again mid-animation.
            WlrLayershell.keyboardFocus: win.anyOpen ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
            exclusionMode: ExclusionMode.Ignore
            color: "transparent"

            anchors {
                top: true
                bottom: true
                left: true
                right: true
            }

            // Everything but the inside of the frame, then the short bar and
            // the open panels back in.
            mask: Region {
                x: win.inner.x
                y: win.inner.y
                width: win.inner.width
                height: win.inner.height
                intersection: Intersection.Xor

                Region {
                    item: mini
                    intersection: Intersection.Subtract
                }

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
            }

            onCentreOpenChanged: {
                if (win.centreOpen)
                    centrePanel.forceActiveFocus();
            }

            onDashboardOpenChanged: {
                if (win.dashboardOpen)
                    dashboardPanel.forceActiveFocus();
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
                        drawer: mini
                        fillColor: Theme.fade(Theme.c.surface, 0.8)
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
            // dashboard, the one panel that opens without a click. Only the
            // screen's outermost pixels count, so a bar along the top does not
            // open it from anywhere on the bar. Declared before the bar, so
            // the bar's modules, drawn above, keep their clicks.
            HoverZone {
                x: win.inner.x + win.inner.width / 3
                y: 0
                width: win.inner.width / 3
                height: Style.frame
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

            // Under `bar.screens = "primary"` (Settings) the other monitors
            // keep only the frame; their popout, opened by a key, still hangs there.
            Bar {
                visible: Theme.hasBar(scope.modelData)
                x: Style.edge === "right" ? win.width - Style.barSize : 0
                y: Style.edge === "bottom" ? win.height - Style.barSize : 0
                width: Style.vertical ? Style.barSize : win.width
                height: Style.vertical ? win.height : Style.barSize
            }

            // The short bar under "split": folded into the start corner of
            // the edge facing the primary, over the windows rather than
            // reserving space. It slides out while the pointer is on that
            // corner of the frame or on it, and for a moment after this
            // monitor switches workspace.
            Drawer {
                id: mini

                edge: Theme.miniEdge(scope.modelData)
                flushStart: true
                open: mini.edge !== "" && (miniZone.containsMouse || mini.hovered || miniPulse.running)
                contentWidth: mini.vertical ? Style.barSize : miniBar.implicitWidth
                contentHeight: mini.vertical ? miniBar.implicitHeight : Style.barSize

                x: mini.edge === "right" ? win.inner.x + win.inner.width - mini.width : win.inner.x
                y: mini.edge === "bottom" ? win.inner.y + win.inner.height - mini.height : win.inner.y

                Bar {
                    id: miniBar

                    anchors.fill: parent
                    opacity: 0.85
                    modules: Theme.miniModules
                }
            }

            MouseArea {
                id: miniZone

                visible: mini.edge !== ""
                hoverEnabled: true
                x: mini.edge === "right" ? win.inner.x + win.inner.width : mini.edge === "left" ? win.inner.x - Style.frame : win.inner.x
                y: mini.edge === "bottom" ? win.inner.y + win.inner.height : mini.edge === "top" ? win.inner.y - Style.frame : win.inner.y
                width: mini.vertical ? Style.frame : mini.contentWidth
                height: mini.vertical ? mini.contentHeight : Style.frame
            }

            Timer {
                id: miniPulse

                interval: 2000
            }

            Connections {
                target: Hyprland.monitorFor(win.screen)

                function onActiveWorkspaceChanged(): void {
                    miniPulse.restart();
                }
            }

            Drawer {
                id: dashboard

                edge: "top"
                open: win.dashboardOpen
                contentWidth: dashboardPanel.implicitWidth
                contentHeight: dashboardPanel.implicitHeight

                anchors.horizontalCenter: parent.horizontalCenter
                anchors.horizontalCenterOffset: (Style.inset("left", scope.modelData) - Style.inset("right", scope.modelData)) / 2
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

                edge: win.side
                flushStart: true
                open: win.centreOpen
                contentWidth: Math.min(centrePanel.implicitWidth, Math.round(win.width / 3))
                contentHeight: centrePanel.implicitHeight

                // By x, not by swapping left and right anchors: when the bar
                // changes sides, both anchors hold for a moment and stretch
                // the shut drawer across the screen, where the frame draws it.
                x: win.side === "right" ? win.width - Style.inset("right", scope.modelData) - centre.width : Style.inset("left", scope.modelData)
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                Centre {
                    id: centrePanel

                    anchors.fill: parent
                    maxHeight: Math.round(win.inner.height * 0.7)
                    side: win.side
                }
            }

            Drawer {
                id: toasts

                edge: win.side
                flushStart: true
                open: win.toastsOpen
                contentWidth: Math.min(toastsPanel.implicitWidth, Math.round(win.width / 3))
                contentHeight: toastsPanel.implicitHeight

                x: win.side === "right" ? win.width - Style.inset("right", scope.modelData) - toasts.width : Style.inset("left", scope.modelData)
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                Toasts {
                    id: toastsPanel

                    anchors.fill: parent
                    side: win.side
                }
            }

            Drawer {
                id: osd

                edge: win.side
                open: win.osdOpen
                contentWidth: osdPanel.implicitWidth
                contentHeight: osdPanel.implicitHeight

                x: win.side === "right" ? win.width - Style.inset("right", scope.modelData) - osd.width : Style.inset("left", scope.modelData)
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: (Style.inset("top", scope.modelData) - Style.inset("bottom", scope.modelData)) / 2

                Sliders {
                    id: osdPanel
                }
            }

            // Level with the bar item it belongs to, kept inside the frame;
            // within a radius of either end of the edge it sits in that
            // corner instead, flaring into the frame there. Placed by the
            // content's final length, not the animated one, so position and
            // size move together instead of the position chasing a target.
            Drawer {
                id: popout

                property real centre: 0
                // Along the bar: from the start of the inner area to where the
                // popout's far end would meet its end.
                readonly property real length: popout.vertical ? popoutPanel.implicitHeight : popoutPanel.implicitWidth
                readonly property real first: popout.vertical ? win.inner.y : win.inner.x
                readonly property real last: first + (popout.vertical ? win.inner.height : win.inner.width) - popout.length
                readonly property real wanted: popout.centre - popout.length / 2
                property real along: popout.flushStart ? popout.first : popout.flushEnd ? popout.last : popout.wanted

                edge: win.barEdge
                flushStart: popout.wanted < popout.first + Style.rounding.large
                flushEnd: !popout.flushStart && popout.wanted > popout.last - Style.rounding.large
                open: win.popoutOpen
                contentWidth: popoutPanel.implicitWidth
                contentHeight: popoutPanel.implicitHeight

                // Against the bar's side of the inner area; the drawer grows
                // away from it, so the far sides move as it opens.
                x: popout.vertical ? (popout.edge === "left" ? win.inner.x : win.inner.x + win.inner.width - popout.width) : popout.along
                y: popout.vertical ? popout.along : (popout.edge === "top" ? win.inner.y : win.inner.y + win.inner.height - popout.height)

                Behavior on along {
                    enabled: popout.visible

                    Anim {}
                }

                Behavior on contentHeight {
                    enabled: popout.vertical

                    Anim {}
                }

                Behavior on contentWidth {
                    enabled: !popout.vertical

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
                anchors.horizontalCenterOffset: (Style.inset("left", scope.modelData) - Style.inset("right", scope.modelData)) / 2
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Style.inset("bottom", scope.modelData)

                Launcher {
                    id: launcherPanel

                    anchors.fill: parent
                    shown: win.launcherOpen
                }
            }
        }
    }
}
