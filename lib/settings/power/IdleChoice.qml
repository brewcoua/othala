// One idle timeout of the desktop (`idle.lock`, `idle.screen_off`,
// `idle.suspend`): a title, what is set now, and the minutes to pick from.
// Never is the key unset.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    property string icon: ""
    property string title: ""
    property string key: ""

    readonly property int minutes: Desktop.get(root.key, 0)

    Layout.fillWidth: true
    spacing: Style.spacing.small

    ListItem {
        Layout.fillWidth: true
        icon: root.icon
        title: root.title
        subtitle: root.minutes === 0 ? "Never" : "After " + root.minutes + (root.minutes === 1 ? " minute" : " minutes")
    }

    Flow {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        spacing: Style.spacing.small

        Repeater {
            model: [0, 1, 2, 5, 10, 15, 30, 60]

            Chip {
                required property int modelData

                text: modelData === 0 ? "Never" : modelData + " min"
                selected: modelData === root.minutes
                onClicked: {
                    if (modelData === 0) {
                        Desktop.unset([root.key]);
                    } else {
                        const pairs = {};
                        pairs[root.key] = modelData;
                        Desktop.set(pairs);
                    }
                }
            }
        }
    }
}
