// Network: wired devices, VPN profiles and Wi-Fi.
//
// A wired device or a VPN goes up or down on click. A Wi-Fi network
// connects on click; the connected one disconnects; a secured one asks for
// its password first, which nmcli ignores for a network it already has a
// profile for. The row being acted on spins until nmcli returns.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Flickable {
    id: root

    // The secured network whose password is being typed, if any.
    property string asking: ""

    // Seven rows tall at most, so a crowded neighbourhood scrolls rather
    // than stretching the panel up the screen; the strongest come first.
    implicitHeight: Math.min(content.implicitHeight, 7 * (Style.iconSize * 2 + Style.spacing.small))
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    Component.onCompleted: Network.viewers++
    Component.onDestruction: Network.viewers--

    ColumnLayout {
        id: content

        width: root.width
        spacing: Style.spacing.small

        StyledText {
            Layout.fillWidth: true
            visible: Network.error !== ""
            text: Network.error
            color: Theme.c.error
            wrapMode: Text.Wrap
        }

        SectionHeader {
            visible: Network.ethernet.length > 0
            text: "Wired"
        }

        Repeater {
            model: Network.ethernet

            ListItem {
                required property var modelData

                readonly property bool up: modelData.state === "connected"

                Layout.fillWidth: true
                icon: Icons.wired
                title: modelData.connection || modelData.device
                subtitle: modelData.device + " · " + modelData.state
                active: up
                onClicked: Network.setDevice(modelData.device, !up)

                Spinner {
                    visible: Network.busy === modelData.device
                }
            }
        }

        SectionHeader {
            visible: Network.vpns.length > 0
            text: "VPN"
        }

        Repeater {
            model: Network.vpns

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: Icons.vpn
                title: modelData.name
                subtitle: modelData.active ? "Connected" : ""
                active: modelData.active
                onClicked: Network.setVpn(modelData, !modelData.active)

                Spinner {
                    visible: Network.busy === modelData.name
                }

                Switch {
                    visible: Network.busy !== modelData.name
                    checked: modelData.active
                    onToggled: on => Network.setVpn(modelData, on)
                }
            }
        }

        SectionHeader {
            text: "Wi-Fi"

            Spinner {
                visible: Network.scanning
            }

            IconButton {
                visible: Network.wifiEnabled && !Network.scanning
                icon: Icons.refresh
                onClicked: Network.rescan()
            }

            Switch {
                checked: Network.wifiEnabled
                onToggled: on => Network.setWifi(on)
            }
        }

        StyledText {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            visible: !Network.wifiEnabled || Network.networks.length === 0
            text: Network.wifiEnabled ? "Searching…" : "Wi-Fi is off"
            color: Theme.c.on_surface_dim
        }

        Repeater {
            model: Network.wifiEnabled ? Network.networks : []

            ColumnLayout {
                id: entry

                required property var modelData

                Layout.fillWidth: true
                spacing: Style.spacing.small

                ListItem {
                    Layout.fillWidth: true
                    icon: Icons.signal(entry.modelData.signal)
                    title: entry.modelData.ssid
                    subtitle: Network.busy === entry.modelData.ssid ? (entry.modelData.active ? "Disconnecting…" : "Connecting…") : (entry.modelData.active ? "Connected" : "")
                    active: entry.modelData.active

                    onClicked: {
                        if (entry.modelData.active)
                            Network.disconnect();
                        else if (entry.modelData.secure)
                            root.asking = root.asking === entry.modelData.ssid ? "" : entry.modelData.ssid;
                        else
                            Network.connect(entry.modelData.ssid, "");
                    }

                    Spinner {
                        visible: Network.busy === entry.modelData.ssid
                    }

                    Glyph {
                        visible: entry.modelData.secure && Network.busy !== entry.modelData.ssid
                        text: Icons.secure
                        color: Theme.c.on_surface_dim
                        font.pixelSize: Style.fontSizes.normal
                    }
                }

                // The password, under its network.
                RowLayout {
                    Layout.fillWidth: true
                    visible: root.asking === entry.modelData.ssid
                    spacing: Style.spacing.small

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: Style.iconSize + 2 * Style.padding.small
                        radius: Math.min(height / 2, Style.rounding.normal)
                        color: Theme.layer(2)

                        TextInput {
                            id: password

                            anchors.fill: parent
                            anchors.leftMargin: Style.padding.larger
                            anchors.rightMargin: Style.padding.larger
                            verticalAlignment: TextInput.AlignVCenter
                            echoMode: TextInput.Password
                            color: Theme.c.on_surface
                            font.family: Theme.fontMono
                            font.pixelSize: Theme.fontSize
                            focus: parent.parent.visible
                            onAccepted: connectButton.clicked()
                        }

                        StyledText {
                            anchors.fill: password
                            visible: password.text === ""
                            text: "Password, or empty if saved"
                            color: Theme.c.on_surface_dim
                        }
                    }

                    IconButton {
                        id: connectButton

                        icon: Icons.forward
                        filled: true
                        onClicked: {
                            Network.connect(entry.modelData.ssid, password.text);
                            password.text = "";
                            root.asking = "";
                        }
                    }
                }
            }
        }
    }
}
