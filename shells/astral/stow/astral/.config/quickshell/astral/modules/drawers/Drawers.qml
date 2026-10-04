// The frame: a border around every screen, the bar as its widest side, and
// the panels that slide out of it.
//
// One full-screen window per monitor draws all of it. Its input mask is the
// frame plus whichever panels are open, so the desktop inside stays
// clickable, and it reserves no space itself — Exclusions does. Frame and
// panel backgrounds are one Shape inside one layer, given the look's opacity
// as a whole: drawn separately, a panel's flare would double the alpha where
// it overlaps the frame.

import QtQuick
import QtQuick.Effects
import QtQuick.Shapes
import Quickshell
import Quickshell.Hyprland
import Quickshell.Wayland
import qs.services
import qs.modules.bar
import qs.modules.dashboard
import qs.modules.launcher
import qs.modules.notifications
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
            // Toasts make way for any panel on the right edge.
            readonly property bool toastsOpen: Notifs.hasPopups && win.focused && !Ui.centre && !Ui.utilities && !Ui.session

            readonly property rect inner: Qt.rect(Look.edge("left"), Look.edge("top"), win.width - Look.edge("left") - Look.edge("right"), win.height - Look.edge("top") - Look.edge("bottom"))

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
                opacity: Look.alpha
                layer.enabled: true
                layer.effect: MultiEffect {
                    shadowEnabled: true
                    blurMax: 15
                    shadowColor: Look.fade(Look.c.base, 0.7)
                }

                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer

                    ShapePath {
                        fillColor: Look.c.surface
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
                            radius: Look.rounding.large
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
                }
            }

            Bar {
                x: Look.barAnchor === "right" ? win.inner.x + win.inner.width : 0
                y: Look.barAnchor === "bottom" ? win.inner.y + win.inner.height : 0
                width: Look.vertical ? Look.barSize : win.width
                height: Look.vertical ? win.height : Look.barSize
            }

            // With the bar elsewhere, the top edge itself opens the
            // dashboard on hover, and leaving the dashboard closes it again.
            MouseArea {
                x: win.inner.x + win.inner.width / 3
                y: 0
                width: win.inner.width / 3
                height: win.inner.y
                enabled: Look.barAnchor !== "top" && !Ui.anyOpen
                hoverEnabled: true
                onEntered: {
                    Ui.show("dashboard");
                    dashboard.byHover = true;
                }
            }

            Drawer {
                id: dashboard

                property bool byHover: false

                edge: "top"
                open: win.dashboardOpen
                contentWidth: dashboardPanel.implicitWidth
                contentHeight: dashboardPanel.implicitHeight

                anchors.horizontalCenter: parent.horizontalCenter
                anchors.horizontalCenterOffset: (Look.edge("left") - Look.edge("right")) / 2
                anchors.top: parent.top
                anchors.topMargin: win.inner.y

                onOpenChanged: {
                    if (!open)
                        byHover = false;
                }

                HoverHandler {
                    onHoveredChanged: {
                        if (!hovered && dashboard.byHover && win.dashboardOpen)
                            Ui.closeAll();
                    }
                }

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
                anchors.rightMargin: Look.edge("right")
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Look.edge("bottom") + Look.rounding.large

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
                open: win.centreOpen
                contentWidth: Math.min(centrePanel.implicitWidth, Math.round(win.width / 3))
                contentHeight: centrePanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Look.edge("right")
                anchors.top: parent.top
                anchors.topMargin: win.inner.y + Look.rounding.large

                Centre {
                    id: centrePanel

                    anchors.fill: parent
                    maxHeight: Math.round(win.inner.height * 0.7)
                }
            }

            Drawer {
                id: toasts

                edge: "right"
                open: win.toastsOpen
                contentWidth: Math.min(toastsPanel.implicitWidth, Math.round(win.width / 3))
                contentHeight: toastsPanel.implicitHeight

                anchors.right: parent.right
                anchors.rightMargin: Look.edge("right")
                anchors.top: parent.top
                anchors.topMargin: win.inner.y + Look.rounding.large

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
                anchors.rightMargin: Look.edge("right")
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: (Look.edge("top") - Look.edge("bottom")) / 2

                SessionMenu {
                    id: sessionPanel

                    anchors.fill: parent
                    shown: win.sessionOpen
                }
            }

            Drawer {
                id: launcher

                edge: "bottom"
                open: win.launcherOpen
                contentWidth: launcherPanel.implicitWidth
                contentHeight: launcherPanel.implicitHeight

                anchors.horizontalCenter: parent.horizontalCenter
                anchors.horizontalCenterOffset: (Look.edge("left") - Look.edge("right")) / 2
                anchors.bottom: parent.bottom
                anchors.bottomMargin: Look.edge("bottom")

                Launcher {
                    id: launcherPanel

                    anchors.fill: parent
                    shown: win.launcherOpen
                }
            }
        }
    }
}
