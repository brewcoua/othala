// A value between two arrows.
import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

RowLayout {
    id: stepper

    property string label: ""
    property string value: ""

    signal step(int delta)

    Layout.fillWidth: true
    spacing: Style.spacing.small

    StyledText {
        Layout.fillWidth: true
        text: stepper.label
        color: Theme.c.on_surface_dim
    }

    IconButton {
        icon: Icons.remove
        onClicked: stepper.step(-1)
    }

    StyledText {
        Layout.minimumWidth: Math.round(Theme.fontSize * 8)
        horizontalAlignment: Text.AlignHCenter
        text: stepper.value
    }

    IconButton {
        icon: Icons.add
        onClicked: stepper.step(1)
    }
}
