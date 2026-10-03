// Log out, and the neighbouring irreversible things.
//
// Nothing here asks for confirmation except by needing a deliberate click on
// a small target: the destructive action on this menu is losing unsaved work,
// and a dialog in front of a power button is the kind of friction people
// learn to click through.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.services
import qs.components

PanelWindow {
    id: root

    visible: Ui.session

    WlrLayershell.namespace: "astral-session"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: root.visible ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

    color: "transparent"
    exclusionMode: ExclusionMode.Ignore

    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    readonly property var actions: [
        {
            "glyph": Icons.lock,
            "label": "Lock",
            "run": () => Session.lock()
        },
        {
            "glyph": Icons.suspend,
            "label": "Suspend",
            "run": () => Session.suspend()
        },
        {
            "glyph": Icons.logout,
            "label": "Log out",
            "run": () => Session.logout()
        },
        {
            "glyph": Icons.reboot,
            "label": "Reboot",
            "run": () => Session.reboot()
        },
        {
            "glyph": Icons.power,
            "label": "Power off",
            "run": () => Session.poweroff()
        }
    ]

    // Keys attach to Items, not to the window, so the dismissing MouseArea
    // carries the focus that Escape needs.
    onVisibleChanged: {
        if (root.visible)
            dismiss.forceActiveFocus();
    }

    MouseArea {
        id: dismiss

        anchors.fill: parent
        focus: true
        onClicked: Ui.closeAll()
        Keys.onEscapePressed: Ui.closeAll()
    }

    Rectangle {
        anchors.fill: parent
        color: Look.fade(Look.c.base, 0.55)
    }

    Row {
        anchors.centerIn: parent
        spacing: Look.gap * 2

        Repeater {
            model: root.actions

            Rectangle {
                id: button

                required property var modelData

                width: Math.round(Look.fontSize * 8)
                height: width
                radius: Look.radius
                color: area.containsMouse ? Look.c.primary : Look.fade(Look.c.surface, Look.alpha)
                border.width: Look.border
                border.color: area.containsMouse ? Look.c.border_active : Look.c.border

                Behavior on color {
                    ColorAnimation {
                        duration: 120
                    }
                }

                Column {
                    anchors.centerIn: parent
                    spacing: Look.pad

                    Glyph {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: button.modelData.glyph
                        color: area.containsMouse ? Look.c.on_primary : Look.c.on_surface
                        font.pixelSize: Math.round(Look.fontSize * 2.6)
                    }

                    StyledText {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: button.modelData.label
                        color: area.containsMouse ? Look.c.on_primary : Look.c.on_surface
                    }
                }

                MouseArea {
                    id: area

                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor

                    onClicked: {
                        Ui.closeAll();
                        button.modelData.run();
                    }
                }
            }
        }
    }
}
