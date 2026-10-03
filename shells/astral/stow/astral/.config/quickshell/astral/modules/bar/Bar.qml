// The bar: one per monitor, drawn as the frame's widest side (Drawers.qml
// places it and paints its background).
//
// Which modules appear and in what order comes from the look's `layout` block
// (SPECS.md §3.1). A "spacer" entry expands to fill, which is how one flat
// list produces a left group, a centre group and a right group without a
// second schema.

import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components

Item {
    id: bar

    Component.onCompleted: {
        if (!Look.barSupported)
            console.warn("astral: layout.bar \"" + Look.barEdge + "\" is not implemented; using the top edge");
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
