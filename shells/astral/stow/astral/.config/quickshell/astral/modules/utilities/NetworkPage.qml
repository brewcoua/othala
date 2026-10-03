// Wi-Fi: the radio, and every network in range. Clicking the connected one
// disconnects it; clicking a secured one asks for its password first, which
// nmcli ignores for a network it already has a profile for.

import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components

Flickable {
    id: root

    // The secured network whose password is being typed, if any.
    property string asking: ""

    implicitHeight: content.implicitHeight
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    Component.onCompleted: Network.rescan()

    ColumnLayout {
        id: content

        width: root.width
        spacing: Look.spacing.small

        ListItem {
            Layout.fillWidth: true
            icon: Network.wifiEnabled ? Icons.wifi : Icons.wifiOff
            title: "Wi-Fi"
            subtitle: Network.wired ? "Wired connection active" : ""
            onClicked: Network.setWifi(!Network.wifiEnabled)

            Switch {
                checked: Network.wifiEnabled
                onToggled: on => Network.setWifi(on)
            }
        }

        StyledText {
            Layout.fillWidth: true
            visible: Network.error !== ""
            text: Network.error
            color: Look.c.error
            wrapMode: Text.Wrap
        }

        Repeater {
            model: Network.wifiEnabled ? Network.networks : []

            ColumnLayout {
                id: entry

                required property var modelData

                Layout.fillWidth: true
                spacing: Look.spacing.small

                ListItem {
                    Layout.fillWidth: true
                    icon: Icons.signal(entry.modelData.signal)
                    title: entry.modelData.ssid
                    subtitle: entry.modelData.active ? "Connected" : ""
                    active: entry.modelData.active

                    onClicked: {
                        if (entry.modelData.active)
                            Network.disconnect();
                        else if (entry.modelData.secure)
                            root.asking = root.asking === entry.modelData.ssid ? "" : entry.modelData.ssid;
                        else
                            Network.connect(entry.modelData.ssid, "");
                    }

                    Glyph {
                        visible: entry.modelData.secure
                        text: Icons.secure
                        color: Look.c.on_surface_dim
                        font.pixelSize: Look.fontSizes.normal
                    }
                }

                // The password, under its network.
                RowLayout {
                    Layout.fillWidth: true
                    visible: root.asking === entry.modelData.ssid
                    spacing: Look.spacing.small

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: Look.iconSize + 2 * Look.padding.small
                        radius: Math.min(height / 2, Look.rounding.normal)
                        color: Look.layer(2)

                        TextInput {
                            id: password

                            anchors.fill: parent
                            anchors.leftMargin: Look.padding.larger
                            anchors.rightMargin: Look.padding.larger
                            verticalAlignment: TextInput.AlignVCenter
                            echoMode: TextInput.Password
                            color: Look.c.on_surface
                            font.family: Look.fontUi
                            font.pixelSize: Look.fontSize
                            focus: parent.parent.visible
                            onAccepted: connectButton.clicked()
                        }

                        StyledText {
                            anchors.fill: password
                            visible: password.text === ""
                            text: "Password, or empty if saved"
                            color: Look.c.on_surface_dim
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
