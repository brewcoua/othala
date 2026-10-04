// One row of the Tweaks pane: a label, the values the key can be set to, and
// the chip that drops the override again.
//
// Every chip goes through `othala theme set` / `othala theme unset`, so the
// engine resolves the result exactly as it would from a terminal and the
// shell repaints from the theme.json that comes back.

import QtQuick
import qs.services
import qs.components

Item {
    id: root

    required property string label
    required property string key

    // [{ text, value }], in the order they should appear.
    required property var options

    property string fallback: "Theme's own"

    readonly property var current: Themes.tweak(root.key)

    implicitHeight: Math.max(name.implicitHeight, chips.implicitHeight)

    StyledText {
        id: name

        anchors.left: parent.left
        anchors.top: parent.top
        width: Math.round(Theme.fontSize * 9)
        height: Math.round(Theme.fontSize * 2.6)
        text: root.label
        color: Theme.c.on_surface_dim
    }

    Flow {
        id: chips

        anchors.left: name.right
        anchors.leftMargin: Theme.padding.normal
        anchors.right: parent.right
        anchors.top: parent.top

        spacing: Theme.padding.small

        Repeater {
            model: root.options

            delegate: Chip {
                id: option

                required property var modelData

                text: option.modelData.text
                selected: root.current !== undefined && String(root.current) === String(option.modelData.value)

                onClicked: Themes.set(root.key, option.modelData.value)
            }
        }

        Chip {
            text: root.fallback
            selected: root.current === undefined

            onClicked: Themes.unset(root.key)
        }
    }
}
