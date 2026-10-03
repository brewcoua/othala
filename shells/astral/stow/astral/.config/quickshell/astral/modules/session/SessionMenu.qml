// Log out, and the neighbouring irreversible things.
//
// A column of large buttons sliding out of the frame's right edge
// (modules/drawers/Drawers.qml). Nothing asks for confirmation except by
// needing a deliberate click or Return: the destructive action on this menu
// is losing unsaved work, and a dialog in front of a power button is the
// kind of friction people learn to click through.

import QtQuick
import qs.services
import qs.components

FocusScope {
    id: root

    property bool shown: false
    property int current: 0

    readonly property real size: Math.round(Look.iconSize * 3)

    readonly property var actions: [
        {
            "icon": Icons.lock,
            "label": "Lock",
            "run": () => Session.lock()
        },
        {
            "icon": Icons.suspend,
            "label": "Suspend",
            "run": () => Session.suspend()
        },
        {
            "icon": Icons.logout,
            "label": "Log out",
            "run": () => Session.logout()
        },
        {
            "icon": Icons.reboot,
            "label": "Reboot",
            "run": () => Session.reboot()
        },
        {
            "icon": Icons.power,
            "label": "Power off",
            "run": () => Session.poweroff()
        }
    ]

    implicitWidth: root.size + 2 * Look.padding.large
    implicitHeight: column.implicitHeight + 2 * Look.padding.large

    onShownChanged: root.current = 0

    function run(index: int): void {
        Ui.closeAll();
        root.actions[index].run();
    }

    focus: true
    Keys.onEscapePressed: Ui.closeAll()
    Keys.onUpPressed: root.current = (root.current + root.actions.length - 1) % root.actions.length
    Keys.onDownPressed: root.current = (root.current + 1) % root.actions.length
    Keys.onReturnPressed: root.run(root.current)
    Keys.onEnterPressed: root.run(root.current)

    Column {
        id: column

        anchors.centerIn: parent
        spacing: Look.spacing.normal

        Repeater {
            model: root.actions

            Rectangle {
                id: button

                required property int index
                required property var modelData

                readonly property bool active: root.current === button.index

                width: root.size
                height: root.size
                radius: button.active ? Look.rounding.large : Look.rounding.normal
                color: button.active ? Look.c.primary : Look.layer(2)

                Accessible.role: Accessible.Button
                Accessible.name: button.modelData.label

                Behavior on radius {
                    Anim {
                        duration: Look.anim.durations.small
                    }
                }

                Behavior on color {
                    CAnim {}
                }

                Glyph {
                    anchors.centerIn: parent
                    text: button.modelData.icon
                    fill: button.active ? 1 : 0
                    color: button.active ? Look.c.on_primary : Look.c.on_surface
                    font.pixelSize: Math.round(root.size * 0.4)
                }

                StateLayer {
                    colour: button.active ? Look.c.on_primary : Look.c.on_surface
                    onEntered: root.current = button.index
                    onClicked: root.run(button.index)
                }
            }
        }
    }
}
