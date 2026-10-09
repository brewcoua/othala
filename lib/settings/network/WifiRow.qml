// One Wi-Fi network: click to connect. A secured network with no saved
// profile asks for its password under the row first.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    required property var network

    property bool asking: false

    readonly property bool busy: Network.busy === root.network.ssid

    Layout.fillWidth: true
    spacing: Style.spacing.small

    ListItem {
        Layout.fillWidth: true
        icon: Icons.signal(root.network.signal)
        title: root.network.ssid
        subtitle: root.busy ? (root.network.active ? "Disconnecting…" : "Connecting…") : (root.network.active ? "Connected" : (root.network.known ? "Saved" : ""))
        active: root.network.active

        onClicked: {
            if (root.network.active)
                return;
            if (root.network.secure && !root.network.known)
                root.asking = !root.asking;
            else
                Network.connect(root.network.ssid, "");
        }

        Spinner {
            visible: root.busy
        }

        Glyph {
            visible: root.network.secure && !root.busy
            text: Icons.secure
            color: Theme.c.on_surface_dim
            font.pixelSize: Style.fontSizes.normal
        }

        Chip {
            visible: root.network.active && !root.busy
            text: "Disconnect"
            onClicked: Network.disconnect()
        }

        Chip {
            visible: root.network.known && !root.busy
            text: "Forget"
            onClicked: Network.forget(root.network.ssid)
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: root.asking
        spacing: Style.spacing.small

        TextField {
            id: password

            Layout.fillWidth: true
            monospace: true
            password: true
            placeholder: "Password"
            onAccepted: connect.clicked()
        }

        IconButton {
            id: connect

            icon: Icons.forward
            filled: true
            enabled: password.text !== ""
            onClicked: {
                Network.connect(root.network.ssid, password.text);
                password.text = "";
                root.asking = false;
            }
        }
    }
}
