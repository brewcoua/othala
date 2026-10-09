import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

RowLayout {
    id: toggle

    property string label: ""
    property bool checked: false

    signal toggled(bool on)

    Layout.fillWidth: true
    spacing: Style.spacing.small

    StyledText {
        Layout.fillWidth: true
        text: toggle.label
        color: Theme.c.on_surface_dim
    }

    Switch {
        checked: toggle.checked
        onToggled: on => toggle.toggled(on)
    }
}
