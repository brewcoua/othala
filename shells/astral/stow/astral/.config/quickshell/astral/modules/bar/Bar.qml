// The bar: one per monitor, drawn as the frame's widest side (Drawers.qml
// places it and paints its background).
//
// Which modules appear and in what order comes from the theme's `layout` block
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
        if (!Theme.barSupported)
            console.warn("astral: layout.bar \"" + Theme.barEdge + "\" is not an edge; using the top one");
    }

    // No theme applied yet. Say so, rather than showing an empty grey
    // strip that reads as a bug in the bar.
    StyledText {
        anchors.centerIn: parent
        visible: !Theme.ready
        text: "no theme applied — run `othala theme use <name>`"
        color: Theme.c.warning
    }

    GridLayout {
        anchors.fill: parent
        anchors.margins: Theme.pad
        columns: Theme.vertical ? 1 : -1
        rowSpacing: Theme.pad
        columnSpacing: Theme.pad
        visible: Theme.ready

        Repeater {
            model: Theme.ready ? Theme.barModules : []

            delegate: Loader {
                id: slot

                required property string modelData

                readonly property bool spacer: slot.modelData === "spacer"

                Layout.fillWidth: slot.spacer && !Theme.vertical
                Layout.fillHeight: slot.spacer && Theme.vertical
                Layout.alignment: Qt.AlignCenter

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
                    case "theme":
                        return theme;
                    case "clock":
                        return clock;
                    case "power":
                        return power;
                    case "status":
                        return statusPill;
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
        id: theme

        ThemeModule {}
    }

    Component {
        id: clock

        Clock {}
    }

    // Not `status`: inside the Loader above that name is Loader.status.
    Component {
        id: statusPill

        StatusModule {}
    }

    Component {
        id: power

        PowerModule {}
    }
}
