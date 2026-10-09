// Every workspace at a glance, with live pictures of its windows where
// Hyprland has them.
//
// Workspaces run from 1 to at least 6, or to the highest that exists, three
// to a row, each drawn at its monitor's proportions with its windows where
// they sit. Clicking a workspace goes there; clicking a window focuses it;
// dragging a window onto another workspace moves it there without following.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import qs.lib.services
import qs.services
import qs.lib.components

Grid {
    id: root

    property bool shown: false
    // The workspace under a window being dragged, or -1.
    property int dropTarget: -1

    // At least this wide, and as wide as three fit across the panel.
    readonly property real tileWidth: Math.max(Math.round(Theme.fontSize * 17), Math.floor((root.width - 2 * root.spacing) / 3))
    readonly property var slots: {
        let last = 6;
        for (const workspace of Hypr.workspaces.values)
            last = Math.max(last, workspace.id);
        const out = [];
        for (let id = 1; id <= last; id++)
            out.push(id);
        return out;
    }

    columns: 3
    spacing: Style.spacing.normal

    // The workspace tile under a point in this item's coordinates, if any.
    function tileAt(x: real, y: real): var {
        const child = root.childAt(x, y);
        return child && child.workspaceId !== undefined ? child : null;
    }

    Repeater {
        model: root.slots

        Rectangle {
            id: tile

            required property int modelData

            readonly property int workspaceId: tile.modelData
            readonly property var workspace: Hypr.workspaces.values.find(w => w.id === tile.workspaceId) ?? null
            readonly property var monitor: tile.workspace?.monitor ?? Hypr.focusedMonitor
            readonly property real scale: root.tileWidth / Math.max(1, tile.monitor?.width ?? 1920)
            readonly property bool active: Hypr.focusedWorkspace?.id === tile.workspaceId

            width: root.tileWidth
            height: Math.round((tile.monitor?.height ?? 1080) * tile.scale)
            radius: Style.rounding.small
            color: Theme.layer(2)
            border.width: tile.active || root.dropTarget === tile.workspaceId ? 2 : 0
            border.color: root.dropTarget === tile.workspaceId ? Theme.c.tertiary : Theme.c.primary
            // A window dragged out of this tile is drawn over the others.
            z: windows.dragging ? 1 : 0

            StateLayer {
                onClicked: {
                    Hypr.focusWorkspace(tile.workspaceId);
                    Ui.closeAll();
                }
            }

            StyledText {
                anchors.centerIn: parent
                text: tile.workspaceId
                font.pixelSize: Style.fontSizes.extraLarge
                font.bold: true
                color: Theme.c.on_surface_dim
                opacity: 0.4
            }

            Item {
                id: windows

                property bool dragging: false

                anchors.fill: parent

                Repeater {
                    model: tile.workspace ? tile.workspace.toplevels.values.filter(t => t.lastIpcObject?.at) : []

                    Rectangle {
                        id: window

                        required property var modelData

                        readonly property var ipc: window.modelData.lastIpcObject

                        x: (window.ipc.at[0] - (tile.monitor?.x ?? 0)) * tile.scale
                        y: (window.ipc.at[1] - (tile.monitor?.y ?? 0)) * tile.scale
                        width: Math.max(8, window.ipc.size[0] * tile.scale)
                        height: Math.max(8, window.ipc.size[1] * tile.scale)
                        radius: Style.rounding.small / 2
                        color: Theme.layer(4)
                        border.width: 1
                        border.color: Hypr.activeToplevel === window.modelData ? Theme.c.primary : Theme.c.border
                        clip: true

                        transform: Translate {
                            x: drag.activeTranslation.x
                            y: drag.activeTranslation.y
                        }

                        ScreencopyView {
                            anchors.fill: parent
                            captureSource: root.shown ? (window.modelData.wayland ?? null) : null
                            live: true
                        }

                        Glyph {
                            anchors.centerIn: parent
                            text: Icons.app(Hypr.appId(window.modelData))
                            font.pixelSize: Math.min(Style.iconSizes.larger, parent.height * 0.6)
                            color: Theme.c.on_surface
                        }

                        TapHandler {
                            onTapped: {
                                Hypr.focusWindow(window.modelData.address);
                                Ui.closeAll();
                            }
                        }

                        DragHandler {
                            id: drag

                            target: null

                            onActiveChanged: {
                                windows.dragging = drag.active;
                                if (drag.active)
                                    return;
                                const to = root.dropTarget;
                                root.dropTarget = -1;
                                if (to > 0 && to !== tile.workspaceId)
                                    Hypr.moveWindow(window.modelData.address, to);
                            }

                            onCentroidChanged: {
                                if (!drag.active)
                                    return;
                                const p = root.mapFromItem(null, drag.centroid.scenePosition.x, drag.centroid.scenePosition.y);
                                root.dropTarget = root.tileAt(p.x, p.y)?.workspaceId ?? -1;
                            }
                        }
                    }
                }
            }
        }
    }
}
