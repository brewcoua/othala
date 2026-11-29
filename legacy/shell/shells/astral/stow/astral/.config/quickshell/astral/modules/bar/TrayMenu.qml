// A tray item's menu. A submenu replaces the list, with a way back.

import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.lib.services
import qs.services
import qs.lib.components

ColumnLayout {
    id: menu

    property var about: null
    property var stack: [menu.about?.menu ?? null]

    spacing: 0

    QsMenuOpener {
        id: opener

        menu: menu.stack[menu.stack.length - 1]
    }

    ListItem {
        Layout.fillWidth: true
        visible: menu.stack.length > 1
        icon: Icons.back
        title: "Back"
        onClicked: menu.stack = menu.stack.slice(0, -1)
    }

    Repeater {
        model: opener.children

        Item {
            id: entry

            required property QsMenuEntry modelData

            Layout.fillWidth: true
            implicitHeight: entry.modelData.isSeparator ? Style.spacing.normal : row.implicitHeight

            Rectangle {
                visible: entry.modelData.isSeparator
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                height: Theme.border
                color: Theme.c.border
            }

            ListItem {
                id: row

                visible: !entry.modelData.isSeparator
                width: parent.width
                enabled: entry.modelData.enabled
                opacity: enabled ? 1 : 0.4
                title: entry.modelData.text
                active: entry.modelData.checkState === Qt.Checked
                onClicked: {
                    if (entry.modelData.hasChildren) {
                        menu.stack = menu.stack.concat([entry.modelData]);
                    } else {
                        entry.modelData.triggered();
                        Ui.closePopout();
                    }
                }

                Glyph {
                    visible: entry.modelData.hasChildren
                    text: Icons.forward
                }
            }
        }
    }
}
