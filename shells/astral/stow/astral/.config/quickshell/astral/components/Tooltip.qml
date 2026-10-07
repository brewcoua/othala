// The name of an icon-only control, over it. Hover shows it after a moment,
// so sweeping across a row does not flash every name; the keyboard sets
// `delay` to 0, as it has no pointer to wait for.

import QtQuick
import QtQuick.Controls as QQC
import qs.services

QQC.ToolTip {
    id: root

    delay: 500
    padding: Theme.padding.small
    x: Math.round((root.parent.width - root.width) / 2)
    y: -root.height - Theme.spacing.small

    contentItem: StyledText {
        text: root.text
        font.pixelSize: Theme.fontSizes.small
    }

    background: Rectangle {
        radius: Theme.rounding.small
        color: Theme.layer(3)
    }
}
