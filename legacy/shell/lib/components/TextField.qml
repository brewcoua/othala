// A single-line text field on a raised surface, with a placeholder shown while
// it is empty. `focus` and forceActiveFocus() reach the input inside.

import QtQuick
import qs.lib.services
import qs.services

FocusScope {
    id: root

    property alias text: input.text
    property alias color: background.color
    property string placeholder: ""
    property bool password: false
    property bool monospace: false

    signal accepted

    implicitHeight: Style.iconSize + 2 * Style.padding.small

    Rectangle {
        id: background

        anchors.fill: parent
        radius: Math.min(height / 2, Style.rounding.normal)
        color: Theme.layer(2)
    }

    TextInput {
        id: input

        anchors.fill: parent
        anchors.leftMargin: Style.padding.larger
        anchors.rightMargin: Style.padding.larger
        verticalAlignment: TextInput.AlignVCenter
        echoMode: root.password ? TextInput.Password : TextInput.Normal
        color: Theme.c.on_surface
        selectionColor: Theme.c.primary
        selectedTextColor: Theme.c.on_primary
        font.family: root.monospace ? Theme.fontMono : Theme.fontUi
        font.pixelSize: Theme.fontSize
        selectByMouse: true
        clip: true
        focus: true
        onAccepted: root.accepted()
    }

    StyledText {
        anchors.fill: input
        visible: input.text === ""
        text: root.placeholder
        color: Theme.c.on_surface_dim
    }
}
