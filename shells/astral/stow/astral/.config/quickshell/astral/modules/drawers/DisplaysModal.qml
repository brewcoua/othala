// The displays settings as a modal over the focused monitor: the panel, the
// scrim behind it, the frame highlight of the monitor selected there, and
// the Keep and Revert card. Laid out in the window's coordinates, so it
// fills the window it is declared in.

import QtQuick
import qs.lib.services
import qs.services
import qs.lib.components
import qs.modules.displays

Item {
    required property var win

    // For the window's input mask.
    property alias scrim: scrim
    property alias cardHit: cardHit
    property alias panel: displaysPanel

    anchors.fill: parent

    // The displays settings light up the frame of the monitor they
    // have selected, so the one on the desk is plain to see.
    Rectangle {
        x: win.inner.x
        y: win.inner.y
        width: win.inner.width
        height: win.inner.height
        radius: Style.rounding.large
        color: "transparent"
        border.width: 3
        border.color: Theme.c.primary
        visible: Ui.displays && Monitors.selected === win.screen.name
    }

    ScreenCard {
        id: card

        output: win.screen.name
        hostsSettings: win.displaysOpen
        anchors.centerIn: parent
    }

    // Keep and Revert take clicks; the rest of the card does not
    // need to.
    Item {
        id: cardHit

        x: card.x
        y: card.y
        width: card.visible && Monitors.confirming ? card.width : 0
        height: card.visible && Monitors.confirming ? card.height : 0
    }

    // The displays settings are a modal: the screen dims behind
    // them, and a click on it closes them.
    Rectangle {
        id: scrim

        width: win.displaysOpen ? win.width : 0
        height: win.displaysOpen ? win.height : 0
        color: "black"
        opacity: win.displaysOpen ? 0.4 : 0
        visible: scrim.opacity > 0

        Behavior on opacity {
            Anim {
                duration: Style.anim.durations.small
            }
        }

        MouseArea {
            anchors.fill: parent
            onClicked: Ui.closeAll()
        }
    }

    Rectangle {
        id: displays

        x: win.inner.x + (win.inner.width - displays.width) / 2
        y: win.inner.y + (win.inner.height - displays.height) / 2
        width: Math.min(displaysPanel.implicitWidth, win.inner.width * 0.92)
        height: Math.min(displaysPanel.implicitHeight, win.inner.height * 0.92)
        radius: Style.rounding.large
        color: Theme.c.surface
        clip: true
        opacity: win.displaysOpen ? 1 : 0
        visible: displays.opacity > 0

        Behavior on opacity {
            Anim {
                duration: Style.anim.durations.small
            }
        }

        // Clicks on the panel stay on the panel, not the scrim.
        MouseArea {
            anchors.fill: parent
        }

        DisplaysPanel {
            id: displaysPanel

            anchors.fill: parent
            shown: win.displaysOpen
            maxHeight: win.inner.height * 0.92
        }
    }
}
