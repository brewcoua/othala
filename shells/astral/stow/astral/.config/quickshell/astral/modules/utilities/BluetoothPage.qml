// Bluetooth: the adapter, the devices it knows, and the ones discovery
// finds. Clicking a known device connects or disconnects it; clicking a
// found one pairs, trusts and connects it. When pairing needs a code, the
// agent's question (Bluetooth.request) sits on top until it is answered.

import QtQuick
import QtQuick.Layouts
// Qualified: unqualified, its Bluetooth singleton hides the service.
import Quickshell.Bluetooth as Bluez
import qs.lib.services
import qs.services
import qs.lib.components

Flickable {
    id: root

    implicitHeight: content.implicitHeight
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    // Discovering only while the page is open: scanning costs power.
    Component.onCompleted: Bluetooth.setScanning(true)
    Component.onDestruction: Bluetooth.setScanning(false)

    // And from the moment it is switched on, if that happens here.
    Connections {
        target: Bluetooth

        function onEnabledChanged(): void {
            Bluetooth.setScanning(Bluetooth.enabled);
        }
    }

    // What a device is doing, or failing that what it is.
    function describe(device: var): string {
        if (device.pairing)
            return "Pairing…";
        if (device.state === Bluez.BluetoothDeviceState.Connecting)
            return "Connecting…";
        if (device.state === Bluez.BluetoothDeviceState.Disconnecting)
            return "Disconnecting…";
        if (device.connected)
            return device.batteryAvailable ? "Connected · " + Math.round(device.battery * 100) + "%" : "Connected";
        return device.paired ? "Paired" : "";
    }

    function busy(device: var): bool {
        return device.pairing || device.state === Bluez.BluetoothDeviceState.Connecting || device.state === Bluez.BluetoothDeviceState.Disconnecting;
    }

    ColumnLayout {
        id: content

        width: root.width
        spacing: Style.spacing.small

        // The agent's question.
        Rectangle {
            Layout.fillWidth: true
            visible: Bluetooth.request !== null
            implicitHeight: ask.implicitHeight + 2 * Style.padding.large
            radius: Style.rounding.normal
            color: Theme.fade(Theme.c.primary, 0.16)

            ColumnLayout {
                id: ask

                readonly property string kind: Bluetooth.request?.kind ?? ""
                readonly property string value: Bluetooth.request?.value ?? ""

                anchors.fill: parent
                anchors.margins: Style.padding.large
                spacing: Style.spacing.normal

                StyledText {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: {
                        switch (ask.kind) {
                        case "confirm":
                            return "Does the device show this code?";
                        case "display":
                            return "Type this code on the device, then Enter";
                        case "pin":
                            return "Enter the device's PIN";
                        case "passkey":
                            return "Enter the code the device shows";
                        default:
                            return "Allow the device to connect?";
                        }
                    }
                }

                StyledText {
                    Layout.alignment: Qt.AlignHCenter
                    visible: ask.kind === "confirm" || ask.kind === "display"
                    text: ask.value
                    font.pixelSize: Style.fontSizes.extraLarge
                    font.bold: true
                    font.letterSpacing: 4
                    color: Theme.c.primary
                }

                Rectangle {
                    Layout.fillWidth: true
                    visible: ask.kind === "pin" || ask.kind === "passkey"
                    implicitHeight: Style.iconSize + 2 * Style.padding.small
                    radius: Math.min(height / 2, Style.rounding.normal)
                    color: Theme.layer(2)

                    TextInput {
                        id: code

                        anchors.fill: parent
                        anchors.leftMargin: Style.padding.larger
                        anchors.rightMargin: Style.padding.larger
                        verticalAlignment: TextInput.AlignVCenter
                        color: Theme.c.on_surface
                        font.family: Theme.fontMono
                        font.pixelSize: Theme.fontSize
                        focus: parent.visible
                        onAccepted: {
                            Bluetooth.answer(code.text);
                            code.text = "";
                        }
                    }
                }

                RowLayout {
                    Layout.alignment: Qt.AlignRight
                    visible: ask.kind !== "display"
                    spacing: Style.spacing.small

                    Chip {
                        text: "Cancel"
                        onClicked: Bluetooth.answer(ask.kind === "pin" || ask.kind === "passkey" ? "" : "no")
                    }

                    Chip {
                        text: ask.kind === "confirm" ? "Pair" : (ask.kind === "authorize" ? "Allow" : "Send")
                        selected: true
                        onClicked: {
                            Bluetooth.answer(ask.kind === "pin" || ask.kind === "passkey" ? code.text : "yes");
                            code.text = "";
                        }
                    }
                }
            }
        }

        ListItem {
            Layout.fillWidth: true
            icon: Bluetooth.enabled ? Icons.bluetooth : Icons.bluetoothOff
            title: Bluetooth.adapter?.name ?? "Bluetooth"
            subtitle: Bluetooth.enabled ? "On" : "Off"
            onClicked: Bluetooth.setEnabled(!Bluetooth.enabled)

            Switch {
                checked: Bluetooth.enabled
                onToggled: on => Bluetooth.setEnabled(on)
            }
        }

        StyledText {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            visible: !Bluetooth.enabled
            text: "Bluetooth is off"
            color: Theme.c.on_surface_dim
        }

        SectionHeader {
            visible: Bluetooth.enabled && Bluetooth.known.length > 0
            text: "My devices"
        }

        Repeater {
            model: Bluetooth.enabled ? Bluetooth.known : []

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: modelData.connected ? Icons.bluetoothConnected : Icons.bluetooth
                title: modelData.name
                subtitle: root.describe(modelData)
                active: modelData.connected
                onClicked: Bluetooth.toggle(modelData)

                Spinner {
                    visible: root.busy(modelData)
                }

                IconButton {
                    visible: !root.busy(modelData)
                    icon: Icons.forget
                    onClicked: Bluetooth.forget(modelData)
                }
            }
        }

        SectionHeader {
            visible: Bluetooth.enabled
            text: "Available"

            Spinner {
                visible: Bluetooth.scanning
            }

            IconButton {
                visible: !Bluetooth.scanning
                icon: Icons.refresh
                onClicked: Bluetooth.setScanning(true)
            }
        }

        StyledText {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            visible: Bluetooth.enabled && Bluetooth.found.length === 0
            text: Bluetooth.scanning ? "Searching…" : "Nothing found"
            color: Theme.c.on_surface_dim
        }

        Repeater {
            model: Bluetooth.enabled ? Bluetooth.found : []

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: Icons.bluetooth
                title: modelData.name
                subtitle: root.describe(modelData) || "Click to pair"
                onClicked: Bluetooth.toggle(modelData)

                Spinner {
                    visible: root.busy(modelData)
                }
            }
        }
    }
}
