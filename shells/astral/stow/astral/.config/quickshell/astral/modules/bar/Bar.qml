// The bar: one per monitor, drawn as the frame's widest side (Drawers.qml
// places it and paints its background).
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

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Style.pad
        spacing: Style.pad
        visible: Theme.ready

        Repeater {
            model: Theme.ready ? Theme.barModules : []

            delegate: Loader {
                id: slot

                required property string modelData

                readonly property bool spacer: slot.modelData === "spacer"

                Layout.fillHeight: slot.spacer || slot.modelData === "activeWindow"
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
