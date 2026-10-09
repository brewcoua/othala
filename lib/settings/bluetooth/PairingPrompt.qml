// The pairing agent's question (Bluetooth.request): confirm a passkey, type
// a PIN, or allow a device. Hidden when nothing is asked.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

Rectangle {
    id: root

    readonly property string kind: Bluetooth.request?.kind ?? ""
    readonly property string value: Bluetooth.request?.value ?? ""
    readonly property bool typed: root.kind === "pin" || root.kind === "passkey"

    Layout.fillWidth: true
    visible: Bluetooth.request !== null
    implicitHeight: ask.implicitHeight + 2 * Style.padding.large
    radius: Style.rounding.normal
    color: Theme.fade(Theme.c.primary, 0.16)

    ColumnLayout {
        id: ask

        anchors.fill: parent
        anchors.margins: Style.padding.large
        spacing: Style.spacing.normal

        StyledText {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: {
                switch (root.kind) {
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
            visible: root.kind === "confirm" || root.kind === "display"
            text: root.value
            font.pixelSize: Style.fontSizes.extraLarge
            font.bold: true
            font.letterSpacing: 4
            color: Theme.c.primary
        }

        Rectangle {
            Layout.fillWidth: true
            visible: root.typed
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
            visible: root.kind !== "display"
            spacing: Style.spacing.small

            Chip {
                text: "Cancel"
                onClicked: Bluetooth.answer(root.typed ? "" : "no")
            }

            Chip {
                text: root.kind === "confirm" ? "Pair" : (root.kind === "authorize" ? "Allow" : "Send")
                selected: true
                onClicked: {
                    Bluetooth.answer(root.typed ? code.text : "yes");
                    code.text = "";
                }
            }
        }
    }
}
