// The focused window: its application's symbol, and its title running down
// the bar (along it on a horizontal bar, unrotated), cut to whatever length
// the other modules leave. With nothing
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

    implicitWidth: Style.vertical ? pill.implicitWidth : 0
    implicitHeight: Style.vertical ? 0 : pill.implicitHeight

    BarPill {
        id: pill

        anchors.centerIn: parent
        popout: root.toplevel ? "activewindow" : ""
        hpad: Style.padding.small

        Glyph {
            text: Icons.app(Hypr.appId(root.toplevel))
            color: pill.highlight ? Theme.c.on_primary : Theme.c.primary
        }

        // A rotated label is still laid out unrotated, so on a vertical bar
        // the holder swaps the text's width and height.
        Item {
            implicitWidth: Style.vertical ? label.height : label.width
            implicitHeight: Style.vertical ? label.width : label.height

            StyledText {
                id: label

                anchors.centerIn: parent
                width: Math.min(label.implicitWidth, Math.max(0, (Style.vertical ? root.height : root.width) - pill.thickness - 2 * Style.spacing.small))
                text: root.title
                elide: Text.ElideRight
                rotation: Style.vertical ? 90 : 0
                color: pill.highlight ? Theme.c.on_primary : Theme.c.primary
            }
        }
    }
}
