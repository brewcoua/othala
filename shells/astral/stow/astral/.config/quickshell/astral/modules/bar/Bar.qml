// The bar, one per monitor.
//
// Which modules appear and in what order comes from the look's `layout` block
// (SPECS.md §3.1). A "spacer" entry expands to fill, which is how one flat
// list produces a left group, a centre group and a right group without a
// second schema.
//
// The window is transparent and the background is drawn inside it: a
// PanelWindow that maps opaque can never become translucent later, and the
// look that decides opacity has not been read when the window first appears.
// The layershell namespace `astral-bar` is what the blur rule in
// generated/hypr-shell.lua matches on.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

Variants {
    id: bars

    model: Quickshell.screens

    PanelWindow {
        id: bar

        required property var modelData

        screen: bar.modelData
        WlrLayershell.namespace: "astral-bar"
        color: "transparent"

        anchors {
            top: Look.barAnchor === "top"
            bottom: Look.barAnchor === "bottom"
            left: true
            right: true
        }

        implicitHeight: Look.barSize

        Component.onCompleted: {
            if (!Look.barSupported)
                console.warn("astral: layout.bar \"" + Look.barEdge + "\" is not implemented; using the top edge");
        }

        Rectangle {
            anchors.fill: parent
            color: Look.fade(Look.c.surface, Look.alpha)

            Behavior on color {
                ColorAnimation {
                    duration: 160
                }
            }
        }

        // No look applied yet. Say so, rather than showing an empty grey
        // strip that reads as a bug in the bar.
        StyledText {
            anchors.centerIn: parent
            visible: !Look.ready
            text: "no look applied — run `othala look use <name>`"
            color: Look.c.warning
        }

        RowLayout {
            anchors.fill: parent
            anchors.margins: Look.pad
            spacing: Look.pad
            visible: Look.ready

            Repeater {
                model: Look.ready ? Look.barModules : []

                delegate: Loader {
                    id: slot

                    required property string modelData

                    readonly property bool spacer: slot.modelData === "spacer"

                    Layout.fillWidth: slot.spacer
                    Layout.alignment: Qt.AlignVCenter

                    sourceComponent: {
                        switch (slot.modelData) {
                        case "workspaces":
                            return workspaces;
                        case "window":
                            return window;
                        case "mpris":
                            return media;
                        case "tray":
                            return tray;
                        case "audio":
                            return audio;
                        case "battery":
                            return battery;
                        case "notifications":
                            return bell;
                        case "look":
                            return look;
                        case "clock":
                            return clock;
                        case "spacer":
                            return null;
                        default:
                            console.warn("astral: unknown bar module \"" + slot.modelData + "\"");
                            return null;
                        }
                    }
                }
            }
        }

        Component {
            id: workspaces

            Workspaces {}
        }

        Component {
            id: window

            FocusedWindow {}
        }

        Component {
            id: media

            Media {}
        }

        Component {
            id: tray

            Tray {}
        }

        Component {
            id: audio

            AudioModule {}
        }

        Component {
            id: battery

            BatteryModule {}
        }

        Component {
            id: bell

            NotificationBell {}
        }

        Component {
            id: look

            LookModule {}
        }

        Component {
            id: clock

            Clock {}
        }
    }
}
