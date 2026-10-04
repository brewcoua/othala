// Hyprland workspaces.
//
// Only the workspaces that exist are drawn. Named workspaces carry a negative
// id in Hyprland's IPC, which is how the scratchpad is filtered out: it is
// reached by its keybind, not by clicking a number.
//
// The focused workspace is marked by one pill that slides between numbers,
// rather than by each number lighting up on its own.

import QtQuick
import Quickshell
import qs.services
import qs.components

Item {
    id: root

    implicitWidth: grid.implicitWidth
    implicitHeight: grid.implicitHeight

    readonly property var list: {
        const out = [];
        for (const workspace of Hypr.workspaces.values) {
            if (workspace.id > 0)
                out.push(workspace);
        }
        out.sort((a, b) => a.id - b.id);
        return out;
    }

    readonly property Item current: {
        const i = root.list.findIndex(w => w.focused);
        return i >= 0 && i < pills.count ? pills.itemAt(i) : null;
    }

    Rectangle {
        visible: root.current !== null
        x: root.current?.x ?? 0
        y: root.current?.y ?? 0
        width: root.current?.width ?? 0
        height: root.current?.height ?? 0
        radius: Math.min(height / 2, Theme.rounding.normal)
        color: Theme.c.primary

        Behavior on x {
            Anim {
                curve: "emphasized"
            }
        }

        Behavior on y {
            Anim {
                curve: "emphasized"
            }
        }
    }

    Grid {
        id: grid

        columns: Theme.vertical ? 1 : Math.max(1, root.list.length)
        spacing: Math.round(Theme.pad / 2)

        Repeater {
            id: pills

            model: root.list

            BarPill {
                id: pill

                required property var modelData

                readonly property bool focused: this.modelData.focused
                readonly property bool urgent: this.modelData.urgent

                hpad: Theme.padding.small

                onClicked: pill.modelData.activate()

                StyledText {
                    text: pill.modelData.name
                    color: {
                        if (pill.focused)
                            return Theme.c.on_primary;
                        if (pill.urgent)
                            return Theme.c.error;
                        return pill.modelData.active ? Theme.c.on_surface : Theme.c.on_surface_dim;
                    }
                    font.bold: pill.focused || pill.urgent
                }
            }
        }
    }
}
