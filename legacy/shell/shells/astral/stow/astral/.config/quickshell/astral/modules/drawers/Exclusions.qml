// The space the frame takes from tiled windows, one edge at a time.
//
// The frame's own window ignores exclusive zones so that it can cover the
// whole screen, so it cannot reserve anything itself. Four invisible windows
// do it instead, each anchored to a single edge, taking no input.

import QtQuick
import Quickshell
import Quickshell.Wayland
import qs.services

Scope {
    id: root

    required property ShellScreen screen

    component Edge: PanelWindow {
        id: zone

        required property string side

        screen: root.screen
        WlrLayershell.namespace: "astral-border"
        color: "transparent"
        mask: Region {}

        implicitWidth: 1
        implicitHeight: 1
        exclusiveZone: Style.inset(zone.side, root.screen)

        anchors {
            top: zone.side === "top"
            bottom: zone.side === "bottom"
            left: zone.side === "left"
            right: zone.side === "right"
        }
    }

    Edge {
        side: "top"
    }

    Edge {
        side: "bottom"
    }

    Edge {
        side: "left"
    }

    Edge {
        side: "right"
    }
}
