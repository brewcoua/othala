// A single-line text field with a placeholder: the name prompts, the hex
// colour and the font filter all use it.

import QtQuick
import qs.lib.services
import qs.lib.components
import qs.services

Rectangle {
    id: root

    property alias text: input.text
    property string placeholder: ""

    signal accepted

    function grab(): void {
        input.forceActiveFocus();
    }

    implicitHeight: Style.iconSize + 2 * Style.padding.small
    radius: Math.min(height / 2, Style.rounding.normal)
    color: Theme.layer(2)

    TextInput {
        id: input

        anchors.fill: parent
        anchors.leftMargin: Style.padding.larger
        anchors.rightMargin: Style.padding.larger
        verticalAlignment: TextInput.AlignVCenter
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
