// The control centre: sliders up front, then tiles for what has a page and
// icon toggles for what is only on or off, a page each for networks,
// Bluetooth, audio devices and power, the displays settings (a modal of
// their own, modules/displays), and the session actions at the foot. The bar's power module and the utilities and session
// keys open it, in the popout beside the bar (Popouts.qml), which also sizes
// and pads it. The status icons open single pages without it.

import QtQuick
import QtQuick.Layouts
import Quickshell.Services.UPower
import qs.lib.services
import qs.services
import qs.lib.components

FocusScope {
    id: root

    property bool shown: false
    // "" for the front page, else the name of one of the pages below.
    property string page: ""

    readonly property var titles: ({
            "network": "Network",
            "bluetooth": "Bluetooth",
            "audio": "Audio devices",
            "battery": "Power"
        })

    implicitHeight: column.implicitHeight
    focus: true

    // The keyboard's session action is set here, not bound: the arrow keys
    // overwrite it, and the panel outlives one opening.
    onShownChanged: {
        if (!root.shown)
            return;
        root.page = "";
        session.current = Ui.session ? 0 : -1;
    }

    Keys.onEscapePressed: {
        if (root.page !== "")
            root.page = "";
        else
            Ui.closeAll();
    }

    component Tile: Rectangle {
        id: tile

        property string icon: ""
        property string label: ""
        property string detail: ""
        property bool on: false
        property string opens: ""

        signal toggled

        Layout.fillWidth: true
        implicitHeight: Style.iconSize * 2 + 2 * Style.padding.small
        radius: Style.rounding.normal
        color: tile.on ? Theme.c.primary : Theme.layer(2)

        Behavior on color {
            CAnim {}
        }

        StateLayer {
            colour: tile.on ? Theme.c.on_primary : Theme.c.on_surface
            onClicked: tile.toggled()
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Style.padding.larger
            anchors.rightMargin: Style.padding.small
            spacing: Style.spacing.small

            Glyph {
                text: tile.icon
                fill: tile.on ? 1 : 0
                color: tile.on ? Theme.c.on_primary : Theme.c.on_surface
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    text: tile.label
                    font.bold: true
                    color: tile.on ? Theme.c.on_primary : Theme.c.on_surface
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: tile.detail !== ""
                    text: tile.detail
                    font.pixelSize: Style.fontSizes.small
                    color: tile.on ? Theme.c.on_primary : Theme.c.on_surface_dim
                }
            }

            IconButton {
                visible: tile.opens !== ""
                icon: Icons.forward
                foreground: tile.on ? Theme.c.on_primary : Theme.c.on_surface
                onClicked: root.page = tile.opens
            }
        }
    }

    // A setting that is only on or off: an icon, named in a tooltip.
    component Toggle: Rectangle {
        id: toggle

        property string icon: ""
        property string label: ""
        property bool on: false

        signal toggled

        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 0
        radius: Style.rounding.normal
        color: toggle.on ? Theme.c.primary : Theme.layer(2)

        Behavior on color {
            CAnim {}
        }

        Glyph {
            anchors.centerIn: parent
            text: toggle.icon
            fill: toggle.on ? 1 : 0
            color: toggle.on ? Theme.c.on_primary : Theme.c.on_surface
        }

        StateLayer {
            id: toggleArea

            colour: toggle.on ? Theme.c.on_primary : Theme.c.on_surface
            onClicked: toggle.toggled()
        }

        Tooltip {
            text: toggle.label
            visible: toggleArea.containsMouse
        }
    }

    ColumnLayout {
        id: column

        anchors.fill: parent
        spacing: Style.spacing.normal

        // The front page.
        ColumnLayout {
            visible: root.page === ""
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

            Slider {
                Layout.fillWidth: true
                visible: Brightness.available
                icon: Icons.brightness
                value: Brightness.percent / 100
                onMoved: v => Brightness.set(Math.round(v * 100))
            }

            // Tiles for what has a page of its own, beside icon toggles for
            // the settings that are only on or off, the two halves as tall
            // as each other.
            RowLayout {
                Layout.fillWidth: true
                spacing: Style.spacing.small

                ColumnLayout {
                    Layout.fillWidth: true
                    Layout.preferredWidth: 0
                    spacing: Style.spacing.small

                    Tile {
                        icon: Network.wired ? Icons.wired : (Network.wifiEnabled ? Icons.wifi : Icons.wifiOff)
                        label: "Network"
                        detail: [Network.wired ? "Wired" : (Network.active?.ssid ?? ""), Network.vpnActive ? "VPN" : ""].filter(s => s !== "").join(" · ")
                        // Wired or Wi-Fi, so the page decides what a click toggles.
                        on: Network.wired || Network.active !== null
                        opens: "network"
                        onToggled: root.page = "network"
                    }

                    Tile {
                        visible: Bluetooth.available
                        icon: Bluetooth.connected.length > 0 ? Icons.bluetoothConnected : (Bluetooth.enabled ? Icons.bluetooth : Icons.bluetoothOff)
                        label: "Bluetooth"
                        detail: Bluetooth.connected.length === 1 ? Bluetooth.connected[0].name : (Bluetooth.connected.length > 1 ? Bluetooth.connected.length + " devices" : "")
                        on: Bluetooth.enabled
                        opens: "bluetooth"
                        onToggled: Bluetooth.setEnabled(!Bluetooth.enabled)
                    }

                    // Cycles saver, balanced and, where there is one, performance.
                    Tile {
                        readonly property var order: Power.hasPerformance ? [PowerProfile.PowerSaver, PowerProfile.Balanced, PowerProfile.Performance] : [PowerProfile.PowerSaver, PowerProfile.Balanced]

                        icon: Power.profile === PowerProfile.PowerSaver ? Icons.powerSaver : (Power.profile === PowerProfile.Performance ? Icons.performance : Icons.balanced)
                        label: "Power"
                        detail: PowerProfile.toString(Power.profile)
                        on: Power.profile !== PowerProfile.Balanced
                        opens: "battery"
                        onToggled: Power.setProfile(order[(order.indexOf(Power.profile) + 1) % order.length])
                    }
                }

                GridLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.preferredWidth: 0
                    columns: 3
                    rowSpacing: Style.spacing.small
                    columnSpacing: Style.spacing.small

                    Toggle {
                        icon: Icons.dnd
                        label: "Do not disturb"
                        on: Notifs.dnd
                        onToggled: Notifs.dnd = !Notifs.dnd
                    }

                    Toggle {
                        icon: Icons.nightLight
                        label: "Night light"
                        on: NightLight.enabled
                        onToggled: NightLight.enabled = !NightLight.enabled
                    }

                    Toggle {
                        icon: Icons.caffeine
                        label: "Keep awake"
                        on: Power.inhibitIdle
                        onToggled: Power.inhibitIdle = !Power.inhibitIdle
                    }

                    Toggle {
                        icon: on ? Icons.micOff : Icons.mic
                        label: "Mute microphone"
                        on: Audio.sourceReady && Audio.sourceMuted
                        onToggled: Audio.toggleSourceMute()
                    }

                    Toggle {
                        icon: Icons.airplane
                        label: "Airplane mode"
                        on: Airplane.enabled
                        onToggled: Airplane.setEnabled(!Airplane.enabled)
                    }

                    Toggle {
                        icon: Icons.gameMode
                        label: "Game mode"
                        on: GameMode.enabled
                        onToggled: GameMode.setEnabled(!GameMode.enabled)
                    }
                }
            }

            ListItem {
                Layout.fillWidth: true
                icon: Icons.headphones
                title: "Audio devices"
                subtitle: Audio.sinkName
                onClicked: root.page = "audio"

                Glyph {
                    text: Icons.forward
                }
            }

            ListItem {
                Layout.fillWidth: true
                icon: Icons.display
                title: "Displays"
                subtitle: Monitors.list.filter(m => !m.disabled).length + " active"
                onClicked: {
                    Monitors.refresh();
                    Ui.closeAll();
                    Ui.openSettings("displays");
                }

                Glyph {
                    text: Icons.forward
                }
            }

            ListItem {
                Layout.fillWidth: true
                icon: Icons.settings
                title: "Settings"
                onClicked: {
                    Ui.closeAll();
                    Ui.openSettings("");
                }

                Glyph {
                    text: Icons.forward
                }
            }

            // Lock, suspend, log out, reboot, power off, one icon tile each,
            // named in a tooltip. Nothing asks for confirmation except by needing a deliberate
            // click or Return: a dialog in front of a power button is
            // friction people learn to click through.
            FocusScope {
                id: session

                // The keyboard's action, from Lock when the session key
                // opened the panel; -1, none, when a click did.
                property int current: -1

                readonly property var actions: [
                    {
                        "icon": Icons.lock,
                        "label": "Lock",
                        "run": () => Session.lock()
                    },
                    {
                        "icon": Icons.suspend,
                        "label": "Suspend",
                        "run": () => Session.suspend()
                    },
                    {
                        "icon": Icons.logout,
                        "label": "Log out",
                        "run": () => Session.logout()
                    },
                    {
                        "icon": Icons.reboot,
                        "label": "Reboot",
                        "run": () => Session.reboot()
                    },
                    {
                        "icon": Icons.power,
                        "label": "Power off",
                        "run": () => Session.poweroff()
                    }
                ]

                function run(index: int): void {
                    Ui.closeAll();
                    session.actions[index].run();
                }

                function move(by: int): void {
                    session.current = (Math.max(0, session.current) + by + session.actions.length) % session.actions.length;
                }

                Layout.fillWidth: true
                Layout.topMargin: Style.spacing.small
                implicitHeight: actionsRow.implicitHeight
                focus: Ui.session

                Keys.onLeftPressed: session.move(-1)
                Keys.onRightPressed: session.move(1)
                Keys.onUpPressed: session.move(-1)
                Keys.onDownPressed: session.move(1)
                Keys.onReturnPressed: session.run(Math.max(0, session.current))
                Keys.onEnterPressed: session.run(Math.max(0, session.current))

                RowLayout {
                    id: actionsRow

                    anchors.left: parent.left
                    anchors.right: parent.right
                    spacing: Style.spacing.small

                    Repeater {
                        model: session.actions

                        Rectangle {
                            id: action

                            required property int index
                            required property var modelData

                            readonly property bool selected: session.current === action.index
                            readonly property color foreground: action.selected ? Theme.c.on_primary : Theme.c.on_surface

                            // Equal widths whatever the label: the layout
                            // shares out the row from a zero preference.
                            Layout.fillWidth: true
                            Layout.preferredWidth: 0
                            implicitHeight: Style.iconSizes.normal + 2 * Style.padding.normal
                            radius: Style.rounding.normal
                            color: action.selected ? Theme.c.primary : Theme.layer(2)

                            Behavior on color {
                                CAnim {}
                            }

                            Glyph {
                                anchors.centerIn: parent
                                text: action.modelData.icon
                                color: action.foreground
                            }

                            StateLayer {
                                id: pointer

                                colour: action.foreground
                                onClicked: session.run(action.index)
                            }

                            Tooltip {
                                text: action.modelData.label
                                visible: pointer.containsMouse || action.selected
                                delay: action.selected ? 0 : 500
                            }
                        }
                    }
                }
            }
        }

        Loader {
            Layout.fillWidth: true
            Layout.fillHeight: true
            active: root.page !== ""
            visible: active
            source: {
                switch (root.page) {
                case "network":
                    return "NetworkPage.qml";
                case "bluetooth":
                    return "BluetoothPage.qml";
                case "audio":
                    return "AudioPage.qml";
                case "battery":
                    return "BatteryPage.qml";
                default:
                    return "";
                }
            }
        }

        // A page's foot: back, and its name, where the front page has the
        // session actions. The panel grows upward from the bottom of the
        // bar, so the foot is what stays under the pointer between pages.
        RowLayout {
            Layout.topMargin: Style.spacing.small
            Layout.preferredHeight: Style.iconSizes.normal + 2 * Style.padding.normal
            visible: root.page !== ""
            spacing: Style.spacing.small

            IconButton {
                icon: Icons.back
                onClicked: root.page = ""
            }

            StyledText {
                Layout.fillWidth: true
                text: root.titles[root.page] ?? ""
                font.pixelSize: Style.fontSizes.larger
                font.bold: true
            }
        }
    }
}
