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
import qs.services
import qs.components
import qs.modules.bar
import qs.modules.dashboard
import qs.modules.launcher
import qs.modules.notifications
import qs.modules.osd
import qs.modules.session
import qs.modules.utilities

Variants {
    model: Quickshell.screens

    Scope {
        id: scope

        required property ShellScreen modelData

        Exclusions {
            screen: scope.modelData
        }

        // Opens `panel` when the pointer arrives, if nothing else is open,
        // and closes it once the pointer has left both this and the panel.
        // A panel opened by a click or a key is left alone.
        component HoverZone: MouseArea {
            id: zone

            property string panel: ""
            property Drawer drawer
            property bool opened: false

            readonly property bool inside: zone.containsMouse || zone.drawer.hovered

            hoverEnabled: true

            onEntered: {
                if (!Ui.anyOpen) {
                    Ui.show(zone.panel);
                    zone.opened = true;
                }
            }

            // The grace covers the gap between zone and panel while the
            // panel is still sliding out under the pointer.
            onInsideChanged: {
                if (zone.inside)
                    leave.stop();
                else if (zone.opened)
                    leave.restart();
            }

            // Its drawer also closes when its monitor loses focus, while the
            // panel stays open in Ui and would follow the pointer to the
            // next monitor; a panel the pointer opened closes instead.
            Connections {
                target: zone.drawer

                function onOpenChanged(): void {
                    if (zone.drawer.open)
                        return;
                    if (zone.opened && Ui[zone.panel])
                        Ui.closeAll();
                    zone.opened = false;
                }
            }

            Timer {
                id: leave

                interval: 200
                onTriggered: {
                    if (zone.opened && !zone.inside)
                        Ui.closeAll();
                }
            }
        }

        PanelWindow {
            id: win

            // Panels open on the monitor that has focus, not on every one.
            readonly property bool focused: Hyprland.focusedMonitor === Hyprland.monitorFor(win.screen)
            readonly property bool centreOpen: Ui.centre && win.focused
            readonly property bool dashboardOpen: Ui.dashboard && win.focused
            readonly property bool utilitiesOpen: Ui.utilities && win.focused
            readonly property bool launcherOpen: Ui.launcher && win.focused
            readonly property bool sessionOpen: Ui.session && win.focused
            readonly property bool anyOpen: win.centreOpen || win.dashboardOpen || win.utilitiesOpen || win.launcherOpen || win.sessionOpen
            // The bar's popout, on the monitor of the bar item it hangs from.
            // It closes a moment after the pointer has left both.
            readonly property bool popoutOpen: Ui.popout !== "" && Ui.popoutItem?.QsWindow.window === win
            readonly property bool popoutInside: Ui.popoutHeld || popout.hovered

            onPopoutInsideChanged: {
                if (win.popoutInside)
                    popoutGrace.stop();
                else
                    popoutGrace.restart();
            }

            onPopoutOpenChanged: win.followPopout()

            // Takes on what Ui says only while open, so the popout keeps its
            // content and place as it slides shut.
            function followPopout(): void {
                if (!win.popoutOpen)
                    return;
                const item = Ui.popoutItem;
                popoutPanel.name = Ui.popout;
                popoutPanel.about = Ui.popoutData;
                popout.centre = item.mapToItem(null, 0, item.height / 2).y;
            }
            // Toasts make way for any panel on the right edge.
            readonly property bool toastsOpen: Notifs.hasPopups && win.focused && !Ui.centre && !Ui.utilities && !Ui.session
            // The sliders are not one of Ui's panels: they show while hovered
            // and for a moment after a volume or brightness change, beside
            // whatever else is open, and never take the keyboard. The session
            // menu hangs in the same place, so it wins.
            readonly property bool osdHovered: osdZone.containsMouse || osd.hovered
            readonly property bool osdOpen: (win.osdHovered || osdGrace.running || (osdPulse.running && win.focused)) && !win.sessionOpen

            onOsdHoveredChanged: {
                if (!win.osdHovered)
                    osdGrace.restart();
            }

            readonly property rect inner: Qt.rect(Theme.edge("left"), Theme.edge("top"), win.width - Theme.edge("left") - Theme.edge("right"), win.height - Theme.edge("top") - Theme.edge("bottom"))

            screen: scope.modelData
            WlrLayershell.namespace: "astral-drawers"
            // OnDemand, not Exclusive: with Exclusive, Hyprland 0.56 clears
            // the focus grab below the moment a panel opens, which closed it
            // again mid-animation.
            WlrLayershell.keyboardFocus: (win.anyOpen || win.popoutOpen) && !refocus.running ? WlrKeyboardFocus.OnDemand : WlrKeyboardFocus.None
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
                    item: utilities
                    intersection: Intersection.Subtract
                }

                Region {
                    item: launcher
                    intersection: Intersection.Subtract
                }

                Region {
                    item: session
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
            }

            onCentreOpenChanged: {
                if (win.centreOpen)
                    centrePanel.forceActiveFocus();
            }

            onUtilitiesOpenChanged: {
                if (win.utilitiesOpen)
                    utilitiesPanel.forceActiveFocus();
            }

            onDashboardOpenChanged: {
                if (win.dashboardOpen)
                    dashboardPanel.forceActiveFocus();
            }

            onLauncherOpenChanged: {
                if (win.launcherOpen)
                    launcherPanel.forceActiveFocus();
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
                target: Themes

                function onBusyChanged(): void {
                    if (!Themes.busy && win.launcherOpen)
                        refocus.restart();
                }
            }

            onSessionOpenChanged: {
                if (win.sessionOpen)
                    sessionPanel.forceActiveFocus();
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
                            radius: Theme.rounding.large
                        }
                    }

                    DrawerShape {
                        drawer: centre
                    }

                    DrawerShape {
                        drawer: dashboard
                    }

                    DrawerShape {
                        drawer: utilities
                    }

                    DrawerShape {
                        drawer: launcher
                    }

                    DrawerShape {
                        drawer: session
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
            }

            // Pushing the pointer to an edge opens the panel that hangs there:
            // the middle of the top edge the dashboard; the top of the right
            // edge the notification centre, its middle the sliders and its
            // foot the control centre; the bottom edge the launcher. The session menu opens only from the
            // power button or its key. Declared before the bar, so the bar's
            // modules, drawn above, keep their clicks.
            HoverZone {
                x: win.inner.x + win.inner.width / 3
                y: 0
                width: win.inner.width / 3
                height: win.inner.y
                panel: "dashboard"
                drawer: dashboard
            }

            HoverZone {
                x: win.inner.x + win.inner.width
                y: win.inner.y
                width: win.width - x
                height: win.inner.height / 3
                panel: "centre"
                drawer: centre
            }

            MouseArea {
                id: osdZone

                x: win.inner.x + win.inner.width
                y: win.inner.y + win.inner.height / 3
                width: win.width - x
                height: win.inner.height / 3
                hoverEnabled: true
            }

            // The grace covers the gap between zone and panel while the
            // panel is still sliding out under the pointer.
            Timer {
                id: osdGrace

                interval: 200
            }

            // Only the monitor showing the popout may close it: on every other
            // one the pointer is never inside.
            Timer {
                id: popoutGrace

                interval: 200
                onTriggered: {
                    if (win.popoutOpen && !win.popoutInside)
                        Ui.closePopout();
                }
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

            HoverZone {
                x: win.inner.x + win.inner.width
                y: win.inner.y + win.inner.height * 2 / 3
                width: win.width - x
                height: win.inner.height / 3
                panel: "utilities"
                drawer: utilities
            }

            HoverZone {
                x: win.inner.x + win.inner.width / 3
                y: win.inner.y + win.inner.height
                width: win.inner.width / 3
                height: win.height - y
                panel: "launcher"
                drawer: launcher
            }

            Bar {
                width: Theme.barSize
                height: win.height
            }

            Drawer {
                id: dashboard

                edge: "top"
                open: win.dashboardOpen
                contentWidth: dashboardPanel.implicitWidth
                contentHeight: dashboardPanel.implicitHeight

                anchors.horizontalCenter: parent.horizontalCenter
                anchors.horizontalCenterOffset: (Theme.edge("left") - Theme.edge("right")) / 2
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                Dashboard {
                    id: dashboardPanel

                    anchors.fill: parent
                    shown: win.dashboardOpen
                }
            }

            Drawer {
                id: utilities

                edge: "right"
                open: win.utilitiesOpen
                contentWidth: utilitiesPanel.implicitWidth
                contentHeight: utilitiesPanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Theme.edge("right")
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Theme.edge("bottom") + Theme.rounding.large

                Utilities {
                    id: utilitiesPanel

                    anchors.fill: parent
                    shown: win.utilitiesOpen
                    maxHeight: Math.round(win.inner.height * 0.85)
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
                anchors.rightMargin: Theme.edge("right")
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
                anchors.rightMargin: Theme.edge("right")
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                Toasts {
                    id: toastsPanel

                    anchors.fill: parent
                }
            }

            Drawer {
                id: session

                edge: "right"
                open: win.sessionOpen
                contentWidth: sessionPanel.implicitWidth
                contentHeight: sessionPanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Theme.edge("right")
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: (Theme.edge("top") - Theme.edge("bottom")) / 2

                SessionMenu {
                    id: sessionPanel

                    anchors.fill: parent
                    shown: win.sessionOpen
                }
            }

            Drawer {
                id: osd

                edge: "right"
                open: win.osdOpen
                contentWidth: osdPanel.implicitWidth
                contentHeight: osdPanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Theme.edge("right")
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: (Theme.edge("top") - Theme.edge("bottom")) / 2

                Sliders {
                    id: osdPanel
                }
            }

            // Level with the bar item it belongs to, kept inside the frame.
            // Placed by the content's final height, not the animated one, so
            // position and size move together instead of y chasing a target.
            Drawer {
                id: popout

                property real centre: 0

                edge: "left"
                open: win.popoutOpen
                contentWidth: popoutPanel.implicitWidth
                contentHeight: popoutPanel.implicitHeight

                anchors.left: parent.left
                anchors.leftMargin: Theme.edge("left")
                y: Math.max(win.inner.y + Theme.rounding.large, Math.min(popout.centre - popoutPanel.implicitHeight / 2, win.inner.y + win.inner.height - Theme.rounding.large - popoutPanel.implicitHeight))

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
                    maxHeight: Math.round(win.inner.height * 0.7)
                }
            }

            Drawer {
                id: launcher

                edge: "bottom"
                open: win.launcherOpen
                contentWidth: launcherPanel.implicitWidth
                contentHeight: launcherPanel.implicitHeight

                anchors.horizontalCenter: parent.horizontalCenter
                anchors.horizontalCenterOffset: (Theme.edge("left") - Theme.edge("right")) / 2
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Theme.edge("bottom")

                Launcher {
                    id: launcherPanel

                    anchors.fill: parent
                    shown: win.launcherOpen
                }
            }
        }
    }
}
