// The name of an icon-only control, over it. Hover shows it after a moment,
// so sweeping across a row does not flash every name; the keyboard sets
// `delay` to 0, as it has no pointer to wait for.

import QtQuick
import QtQuick.Controls as QQC
import qs.lib.services
import qs.services

QQC.ToolTip {
    id: root

    delay: 500
    padding: Style.padding.small
    x: Math.round((root.parent.width - root.width) / 2)
    y: -root.height - Style.spacing.small

    contentItem: StyledText {
        text: root.text
        font.pixelSize: Style.fontSizes.small
    }

    background: Rectangle {
        radius: Style.rounding.small
        color: Theme.layer(3)
    }
}
