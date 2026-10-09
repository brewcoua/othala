// What every page of the Settings app is built on: its title, then a
// scrolling column for the page's own content (`content`).

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

Flickable {
    id: root

    property string title: ""

    default property alias content: column.data

    contentWidth: width
    contentHeight: column.implicitHeight + 2 * Style.padding.larger
    boundsBehavior: Flickable.StopAtBounds
    clip: true

    ColumnLayout {
        id: column

        x: Style.padding.larger
        y: Style.padding.larger
        width: root.width - 2 * Style.padding.larger
        spacing: Style.spacing.normal

        StyledText {
            text: root.title
            font.pixelSize: Theme.fontSize * 1.5
            font.bold: true
        }
    }
}
