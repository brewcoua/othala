// "Connect to hidden network…": a network that does not broadcast its name
// is joined by typing it, so it can only be reached through nmcli.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    property bool open: false

    Layout.fillWidth: true
    spacing: Style.spacing.small

    ListItem {
        Layout.fillWidth: true
        icon: Icons.add
        title: "Connect to hidden network…"
        onClicked: root.open = !root.open
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.open
        spacing: Style.spacing.small

        TextField {
            id: ssid

            Layout.fillWidth: true
            monospace: true
            placeholder: "Network name"
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Style.spacing.small

            TextField {
                id: password

                Layout.fillWidth: true
                monospace: true
                password: true
                placeholder: "Password, or empty for an open network"
                onAccepted: connect.clicked()
            }

            IconButton {
                id: connect

                icon: Icons.forward
                filled: true
                enabled: ssid.text !== ""
                onClicked: {
                    Network.connectHidden(ssid.text, password.text);
                    ssid.text = "";
                    password.text = "";
                    root.open = false;
                }
            }
        }
    }
}
