// A list section's name: small, dim capitals above its rows, with room at
// the end for one control (`trailing`), such as a rescan button.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services

RowLayout {
    id: root

    property string text: ""

    default property alias trailing: end.data

    Layout.fillWidth: true
    Layout.topMargin: Style.spacing.small
    spacing: Style.spacing.small

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        text: root.text
        font.pixelSize: Style.fontSizes.small
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 1
        font.weight: Font.Medium
        color: Theme.c.on_surface_dim
    }

    Row {
        id: end

        spacing: Style.spacing.small
    }
}
