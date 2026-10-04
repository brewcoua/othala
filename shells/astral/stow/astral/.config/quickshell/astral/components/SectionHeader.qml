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
    Layout.topMargin: Look.spacing.small
    spacing: Look.spacing.small

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Look.padding.normal
        text: root.text
        font.pixelSize: Look.fontSizes.small
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 1
        font.weight: Font.Medium
        color: Look.c.on_surface_dim
    }

    Row {
        id: end

        spacing: Look.spacing.small
    }
}
