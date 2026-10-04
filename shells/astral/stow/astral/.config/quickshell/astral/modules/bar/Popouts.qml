// What hovering a bar module opens beside the bar (Ui.popout): a network,
// Bluetooth or audio page from the control centre, the battery and power
// profiles, a live preview of the focused window, or a tray item's menu.
// Drawers.qml hangs it from the bar, level with the module, and holds
// `name` and `about` (Ui.popout, Ui.popoutData) while it slides shut.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Services.UPower
import Quickshell.Wayland
import qs.services
import qs.components
import qs.modules.utilities

Item {
    id: root

    property string name: ""
    property var about: null
    property real maxHeight: 0

    readonly property var titles: ({
            "network": "Network",
            "bluetooth": "Bluetooth",
            "audio": "Audio",
            "battery": "Battery"
        })

    implicitWidth: Math.round(Theme.fontSize * 24)
    implicitHeight: Math.min(root.maxHeight, column.implicitHeight + 2 * Theme.padding.large)

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Theme.padding.large
        spacing: Theme.spacing.normal

        StyledText {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.titles[root.name] ?? ""
            font.pixelSize: Theme.fontSizes.larger
            font.bold: true
        }

        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            sourceComponent: {
                switch (root.name) {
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
                case "traymenu":
                    return trayMenu;
                default:
                    return null;
                }
            }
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
            spacing: Theme.spacing.normal

            Slider {
                Layout.fillWidth: true
                icon: Icons.volume(Audio.volume, Audio.muted)
                value: Audio.muted ? 0 : Audio.volume
                onMoved: v => Audio.setVolume(v)
                onIconClicked: Audio.toggleMute()
            }

            AudioPage {
                Layout.fillWidth: true
                Layout.fillHeight: true
            }
        }
    }

    Component {
        id: battery

        ColumnLayout {
            id: profiles

            spacing: Theme.spacing.normal

            readonly property var order: Power.hasPerformance ? [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance] : [PowerProfile.PowerSaver, PowerProfile.Balanced]

            RowLayout {
                visible: Battery.present
                spacing: Theme.spacing.small

                Glyph {
                    text: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
                    color: Battery.low ? Theme.c.error : Theme.c.primary
                }

                StyledText {
                    text: Math.round(Battery.percentage) + "%"
                    font.bold: true
                }

                StyledText {
                    Layout.fillWidth: true
                    text: Battery.timeText()
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                spacing: Theme.spacing.small

                Repeater {
                    model: profiles.order

                    Chip {
                        required property int modelData

                        Layout.fillWidth: true
                        glyph: modelData === PowerProfile.PowerSaver ? Icons.powerSaver : (modelData === PowerProfile.Performance ? Icons.performance : Icons.balanced)
                        text: PowerProfile.toString(modelData)
                        selected: Power.profile === modelData
                        onClicked: Power.setProfile(modelData)
                    }
                }
            }
        }
    }

    Component {
        id: activeWindow

        ColumnLayout {
            readonly property var toplevel: Hypr.activeToplevel

            spacing: Theme.spacing.small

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

    // A tray item's menu. A submenu replaces the list, with a way back.
    Component {
        id: trayMenu

        ColumnLayout {
            id: menu

            property var stack: [root.about?.menu ?? null]

            spacing: 0

            QsMenuOpener {
                id: opener

                menu: menu.stack[menu.stack.length - 1]
            }

            ListItem {
                Layout.fillWidth: true
                visible: menu.stack.length > 1
                icon: Icons.back
                title: "Back"
                onClicked: menu.stack = menu.stack.slice(0, -1)
            }

            Repeater {
                model: opener.children

                Item {
                    id: entry

                    required property QsMenuEntry modelData

                    Layout.fillWidth: true
                    implicitHeight: entry.modelData.isSeparator ? Theme.spacing.normal : row.implicitHeight

                    Rectangle {
                        visible: entry.modelData.isSeparator
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width
                        height: Theme.border
                        color: Theme.c.border
                    }

                    ListItem {
                        id: row

                        visible: !entry.modelData.isSeparator
                        width: parent.width
                        enabled: entry.modelData.enabled
                        opacity: enabled ? 1 : 0.4
                        title: entry.modelData.text
                        active: entry.modelData.checkState === Qt.Checked
                        onClicked: {
                            if (entry.modelData.hasChildren) {
                                menu.stack = menu.stack.concat([entry.modelData]);
                            } else {
                                entry.modelData.triggered();
                                Ui.closePopout();
                            }
                        }

                        Glyph {
                            visible: entry.modelData.hasChildren
                            text: Icons.forward
                        }
                    }
                }
            }
        }
    }
}
