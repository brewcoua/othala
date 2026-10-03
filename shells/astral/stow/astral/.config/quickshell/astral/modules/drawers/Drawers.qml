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
import qs.modules.notifications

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

            readonly property rect inner: Qt.rect(Look.edge("left"), Look.edge("top"), win.width - Look.edge("left") - Look.edge("right"), win.height - Look.edge("top") - Look.edge("bottom"))

            screen: scope.modelData
            WlrLayershell.namespace: "astral-drawers"
            WlrLayershell.keyboardFocus: win.centreOpen ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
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
            }

            onCentreOpenChanged: {
                if (win.centreOpen)
                    centrePanel.forceActiveFocus();
            }

            // A click anywhere outside this window closes what it has open.
            HyprlandFocusGrab {
                windows: [win]
                active: win.centreOpen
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
                }
            }

            Bar {
                x: Look.barAnchor === "right" ? win.inner.x + win.inner.width : 0
                y: Look.barAnchor === "bottom" ? win.inner.y + win.inner.height : 0
                width: Look.vertical ? Look.barSize : win.width
                height: Look.vertical ? win.height : Look.barSize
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
        }
    }
}
