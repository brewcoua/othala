// A list section's name: small, dim capitals above its rows, with room at
// the end for one control (`trailing`), such as a rescan button.

import QtQuick
import QtQuick.Layouts
import qs.services

RowLayout {
    id: root

    property string text: ""

    default property alias trailing: end.data

    Layout.fillWidth: true
    Layout.topMargin: Theme.spacing.small
    spacing: Theme.spacing.small

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Theme.padding.normal
        text: root.text
        font.pixelSize: Theme.fontSizes.small
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 1
        font.weight: Font.Medium
        color: Theme.c.on_surface_dim
    }

    Row {
        id: end

        spacing: Theme.spacing.small
    }
}
