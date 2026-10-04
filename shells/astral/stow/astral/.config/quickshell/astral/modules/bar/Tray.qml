// The system tray.
//
// Left click activates an item, right click opens its menu where it has one,
// and hovering one with a menu shows that menu beside the bar.
// Items marked Passive are hidden: the specification means them to be, and a
// tray full of dormant icons is what made trays unpopular.

import QtQuick
import Quickshell
import Quickshell.Services.SystemTray
import Quickshell.Widgets
import qs.services
import qs.components

Column {
    id: root

    spacing: Math.round(Theme.pad / 2)

    readonly property var items: {
        const out = [];
        for (const item of SystemTray.items.values) {
            if (item.status !== Status.Passive)
                out.push(item);
        }
        return out;
    }

    Repeater {
        model: root.items

        BarPill {
            id: pill

            required property var modelData

            hpad: Theme.padding.small
            popout: pill.modelData.hasMenu ? "traymenu" : ""
            popoutData: pill.modelData

            onClicked: {
                if (pill.modelData.onlyMenu)
                    pill.openMenu();
                else
                    pill.modelData.activate();
            }

            onRightClicked: pill.openMenu()
            onMiddleClicked: pill.modelData.secondaryActivate()

            function openMenu(): void {
                if (!pill.modelData.hasMenu)
                    return;
                const at = pill.mapToItem(null, 0, pill.height);
                pill.modelData.display(pill.QsWindow.window, at.x, at.y);
            }

            IconImage {
                source: pill.modelData.icon
                implicitSize: Theme.iconSize
            }
        }
    }
}
