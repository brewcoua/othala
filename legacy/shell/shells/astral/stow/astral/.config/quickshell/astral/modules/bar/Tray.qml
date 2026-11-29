// The system tray.
//
// Left click activates an item, and right click opens its menu beside the
// bar where it has one. The items share one long pill.
// Items marked Passive are hidden: the specification means them to be, and a
// tray full of dormant icons is what made trays unpopular.

import QtQuick
import Quickshell.Services.SystemTray
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.components

Rectangle {
    id: root

    visible: root.items.length > 0
    implicitWidth: icons.implicitWidth
    implicitHeight: icons.implicitHeight
    radius: Math.min(root.width, root.height) / 2
    color: Theme.layer(2)

    readonly property var items: {
        const out = [];
        for (const item of SystemTray.items.values) {
            if (item.status !== Status.Passive)
                out.push(item);
        }
        return out;
    }

    Grid {
        id: icons

        columns: Style.vertical ? 1 : 1000
        topPadding: Style.vertical ? Style.padding.small / 2 : 0
        bottomPadding: Style.vertical ? Style.padding.small / 2 : 0
        leftPadding: Style.vertical ? 0 : Style.padding.small / 2
        rightPadding: Style.vertical ? 0 : Style.padding.small / 2

        Repeater {
            model: root.items

            BarPill {
                id: pill

                required property var modelData

                implicitWidth: Style.vertical ? thickness : Style.iconSize + Style.padding.small
                implicitHeight: Style.vertical ? Style.iconSize + Style.padding.small : thickness

                onClicked: {
                    if (pill.modelData.onlyMenu)
                        pill.openMenu();
                    else
                        pill.modelData.activate();
                }

                onRightClicked: pill.openMenu()
                onMiddleClicked: pill.modelData.secondaryActivate()

                function openMenu(): void {
                    if (pill.modelData.hasMenu)
                        Ui.togglePopout("traymenu", pill, pill.modelData, false);
                }

                IconImage {
                    source: pill.modelData.icon
                    implicitSize: Style.ink(Style.iconSizes.normal)
                }
            }
        }
    }
}
