// The bar: one per monitor, drawn as the frame's widest side (Drawers.qml
// places it on the edge Style.edge names and paints its background). Its
// modules run down it on the left and right edges, along it on the top and
// bottom.
//
// Which modules appear and in what order comes from `bar.modules` in the
// shell's settings (lib Settings). A "spacer" entry expands to fill, which is how one flat
// list produces a left group, a centre group and a right group without a
// second schema.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Item {
    id: bar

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
        anchors.margins: Style.pad
        // One column down a vertical bar; on a horizontal one every module
        // takes a column of its own, in a single row.
        columns: Style.vertical ? 1 : 1000
        rowSpacing: Style.pad
        columnSpacing: Style.pad
        visible: Theme.ready

        Repeater {
            model: Theme.ready ? Theme.barModules : []

            delegate: Loader {
                id: slot

                required property string modelData

                readonly property bool spacer: slot.modelData === "spacer"
                readonly property bool fill: slot.spacer || slot.modelData === "activeWindow"

                Layout.fillHeight: Style.vertical && slot.fill
                Layout.fillWidth: !Style.vertical && slot.fill
                Layout.alignment: Qt.AlignCenter

                sourceComponent: {
                    switch (slot.modelData) {
                    case "logo":
                        return logo;
                    case "workspaces":
                        return workspaces;
                    case "activeWindow":
                        return activeWindow;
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
        id: logo

        Logo {}
    }

    Component {
        id: workspaces

        Workspaces {}
    }

    Component {
        id: activeWindow

        ActiveWindow {}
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
