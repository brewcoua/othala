// The focused window: its application's symbol, and its title running down
// the bar, cut to whatever height the other modules leave. With nothing
// focused, the desktop. A click shows a live preview beside the bar.

import QtQuick
import qs.lib.services
import qs.services
import qs.components
import qs.lib.components

Item {
    id: root

    readonly property var toplevel: Hypr.activeToplevel
    readonly property string title: root.toplevel ? root.toplevel.title : "Desktop"

    implicitWidth: pill.implicitWidth

    BarPill {
        id: pill

        anchors.centerIn: parent
        popout: root.toplevel ? "activewindow" : ""
        hpad: Style.padding.small

        Glyph {
            text: Icons.app(Hypr.appId(root.toplevel))
            color: pill.highlight ? Theme.c.on_primary : Theme.c.primary
        }

        // A rotated label is still laid out unrotated, so the holder swaps
        // the text's width and height.
        Item {
            implicitWidth: label.height
            implicitHeight: label.width

            StyledText {
                id: label

                anchors.centerIn: parent
                width: Math.min(label.implicitWidth, Math.max(0, root.height - pill.thickness - 2 * Style.spacing.small))
                text: root.title
                elide: Text.ElideRight
                rotation: 90
                color: pill.highlight ? Theme.c.on_primary : Theme.c.primary
            }
        }
    }
}
