// Hyprland workspaces.
//
// Only the workspaces that exist are drawn. Named workspaces carry a negative
// id in Hyprland's IPC, which is how the scratchpad is filtered out: it is
// reached by its keybind, not by clicking a number.

import QtQuick
import Quickshell
import qs.services
import qs.components

Row {
    id: root

    spacing: Math.round(Look.pad / 2)

    readonly property var list: {
        const out = [];
        for (const workspace of Hypr.workspaces.values) {
            if (workspace.id > 0)
                out.push(workspace);
        }
        out.sort((a, b) => a.id - b.id);
        return out;
    }

    Repeater {
        model: root.list

        BarPill {
            id: pill

            required property var modelData

            readonly property bool focused: this.modelData.focused
            readonly property bool urgent: this.modelData.urgent

            hpad: Math.round(Look.pad * 0.75)
            highlight: pill.focused

            onClicked: pill.modelData.activate()

            StyledText {
                text: pill.modelData.name
                color: {
                    if (pill.focused)
                        return Look.c.on_primary;
                    if (pill.urgent)
                        return Look.c.error;
                    return pill.modelData.active ? Look.c.on_surface : Look.c.on_surface_dim;
                }
                font.bold: pill.focused || pill.urgent
            }
        }
    }
}
