// A single-line text field with a placeholder, for the SSID and password
// the network page asks for.

import QtQuick
import qs.lib.components
import qs.lib.services
import qs.services

Rectangle {
    id: root

    property alias text: input.text
    property string placeholder: ""
    property bool password: false

    signal accepted

    implicitHeight: Style.iconSize + 2 * Style.padding.small
    radius: Math.min(height / 2, Style.rounding.normal)
    color: Theme.layer(2)

    TextInput {
        id: input

        anchors.fill: parent
        anchors.leftMargin: Style.padding.larger
        anchors.rightMargin: Style.padding.larger
        verticalAlignment: TextInput.AlignVCenter
        echoMode: root.password ? TextInput.Password : TextInput.Normal
        color: Theme.c.on_surface
        font.family: Theme.fontMono
        font.pixelSize: Theme.fontSize
        clip: true
        onAccepted: root.accepted()
    }

    StyledText {
        anchors.fill: input
        visible: input.text === ""
        text: root.placeholder
        color: Theme.c.on_surface_dim
    }
}
