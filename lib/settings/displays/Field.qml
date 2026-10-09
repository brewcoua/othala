import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Rectangle {
    id: field

    property string placeholder: ""
    property alias text: input.text

    signal accepted

    Layout.fillWidth: true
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
        onAccepted: field.accepted()
    }

    StyledText {
        anchors.fill: input
        visible: input.text === "" && !input.activeFocus
        text: field.placeholder
        color: Theme.c.on_surface_dim
    }
}
