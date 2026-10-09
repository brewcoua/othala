// What a click on a bar module opens beside the bar (Ui.popout): the control
// centre, one of its pages on its own for a status icon, a live preview of
// the focused window, the playing track, a tray item's menu, or the context menu of any other
// bar item. It stays until a click outside, Escape or the same click
// again closes it.
//
// Drawers.qml hangs it from the bar, level with the module, and holds
// `name` and `about` (Ui.popout, Ui.popoutData) while it slides shut.

import QtQuick
import QtQuick.Layouts
import Quickshell.Wayland
import qs.lib.services
import qs.services
import qs.lib.components
import qs.modules.utilities

FocusScope {
    id: root

    property string name: ""
    property var about: null
    property bool shown: false
    property real maxHeight: 0

    readonly property var titles: ({
            "network": "Network",
            "bluetooth": "Bluetooth",
            "audio": "Audio",
            "battery": "Power"
        })

    implicitWidth: Math.round(Theme.fontSize * (root.name === "control" ? 30 : root.name === "context" ? 16 : 24))
    implicitHeight: Math.min(root.maxHeight, column.implicitHeight + 2 * Style.padding.large)

    Keys.onEscapePressed: Ui.closeAll()

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Style.padding.large
        spacing: Style.spacing.normal

        StyledText {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.titles[root.name] ?? ""
            font.pixelSize: Style.fontSizes.larger
            font.bold: true
        }

        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            focus: true
            sourceComponent: {
                switch (root.name) {
                case "control":
                    return control;
                case "network":
                    return network;
                case "bluetooth":
                    return bluetooth;
                case "audio":
                    return audio;
                case "battery":
                    return battery;
                case "activewindow":
                    return activeWindow;
                case "media":
                    return media;
                case "traymenu":
                    return trayMenu;
                case "context":
                    return context;
                default:
                    return null;
                }
            }
        }
    }

    Component {
        id: control

        Utilities {
            shown: root.shown
        }
    }

    Component {
        id: network

        NetworkPage {}
    }

    Component {
        id: bluetooth

        BluetoothPage {}
    }

    Component {
        id: audio

        ColumnLayout {
            spacing: Style.spacing.normal

            Slider {
                Layout.fillWidth: true
                icon: Icons.volume(Audio.volume, Audio.muted)
                value: Audio.muted ? 0 : Audio.volume
                onMoved: v => Audio.setVolume(v)
                onIconClicked: Audio.toggleMute()
            }

            Slider {
                Layout.fillWidth: true
                visible: Audio.sourceReady
                icon: Audio.sourceMuted ? Icons.micOff : Icons.mic
                value: Audio.sourceMuted ? 0 : Audio.sourceVolume
                onMoved: v => Audio.setSourceVolume(v)
                onIconClicked: Audio.toggleSourceMute()
            }

            AudioPage {
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }

    Component {
        id: battery

        BatteryPage {}
    }

    Component {
        id: activeWindow

        ColumnLayout {
            readonly property var toplevel: Hypr.activeToplevel

            spacing: Style.spacing.small

            ScreencopyView {
                Layout.fillWidth: true
                Layout.preferredHeight: hasContent ? width * sourceSize.height / sourceSize.width : width * 9 / 16
                captureSource: parent.toplevel?.wayland ?? null
                live: true
            }

            StyledText {
                Layout.fillWidth: true
                text: parent.toplevel?.title ?? ""
                font.bold: true
                elide: Text.ElideRight
            }

            StyledText {
                Layout.fillWidth: true
                text: Hypr.appId(parent.toplevel)
                color: Theme.c.on_surface_dim
                elide: Text.ElideRight
            }
        }
    }

    Component {
        id: media

        MediaPopout {}
    }

    Component {
        id: trayMenu

        TrayMenu {
            about: root.about
        }
    }

    Component {
        id: context

        ContextMenu {
            about: root.about
        }
    }
}
