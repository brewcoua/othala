// Hyprland workspaces on this bar's monitor, with what is in them.
//
// Slots run from 1 to at least 5, or to the highest workspace that exists.
// A slot whose workspace lives on another monitor is left out, so each bar
// shows its own. Under each number, a symbol per window (Icons.app), up to
// four. Named workspaces carry a negative id and are not slots: the special
// one shown on this monitor, if any, sits on top and dims the rest.
//
// The active workspace is marked by one pill that travels between slots.
// Its two ends move separately, the leading one first, so it stretches
// towards where it is going and then catches up.

import QtQuick
import Quickshell
import qs.lib.services
import qs.services
import qs.components
import qs.lib.components

Item {
    id: root

    readonly property var monitor: Hypr.monitorFor(root.QsWindow.window?.screen ?? null)
    readonly property bool monitorFocused: Hypr.focusedMonitor === root.monitor
    readonly property string special: Hypr.special(root.monitor)

    readonly property var slots: {
        const byId = {};
        let last = 5;
        for (const workspace of Hypr.workspaces.values) {
            if (workspace.id > 0) {
                byId[workspace.id] = workspace;
                last = Math.max(last, workspace.id);
            }
        }
        const out = [];
        for (let id = 1; id <= last; id++) {
            const workspace = byId[id] ?? null;
            if (workspace === null || workspace.monitor === root.monitor)
                out.push({
                    "id": id,
                    "workspace": workspace
                });
        }
        return out;
    }

    readonly property int activeId: root.monitor?.activeWorkspace?.id ?? -1
    readonly property Item current: {
        const i = root.slots.findIndex(s => s.id === root.activeId);
        return i >= 0 && i < slotItems.count ? slotItems.itemAt(i) : null;
    }

    implicitWidth: Style.iconSize + 2 * Style.padding.small
    implicitHeight: column.implicitHeight

    WheelHandler {
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: event => {
            const next = root.activeId + (event.angleDelta.y > 0 ? -1 : 1);
            if (next >= 1 && next <= 10)
                Hypr.focusWorkspace(next);
        }
    }

    Rectangle {
        id: indicator

        readonly property real goalTop: root.current ? column.y + list.y + root.current.y : 0
        readonly property real goalBottom: root.current ? indicator.goalTop + root.current.height : 0
        property real shownTop: indicator.goalTop
        property real shownBottom: indicator.goalBottom

        Behavior on shownTop {
            Anim {
                duration: indicator.goalTop < indicator.shownTop ? Style.anim.durations.expressiveDefault : Style.anim.durations.expressiveDefault * 1.5
            }
        }

        Behavior on shownBottom {
            Anim {
                duration: indicator.goalBottom > indicator.shownBottom ? Style.anim.durations.expressiveDefault : Style.anim.durations.expressiveDefault * 1.5
            }
        }

        visible: root.current !== null
        width: root.width
        y: indicator.shownTop
        height: indicator.shownBottom - indicator.shownTop
        radius: Math.min(width / 2, Style.rounding.normal)
        color: root.monitorFocused ? Theme.c.primary : Theme.layer(3)
        opacity: root.special === "" ? 1 : 0.5
    }

    Column {
        id: column

        width: root.width
        spacing: Math.round(Style.pad / 2)

        BarPill {
            visible: root.special !== ""
            width: root.width
            highlight: true
            color: Theme.c.tertiary

            onClicked: Hypr.toggleSpecial(root.special)

            Glyph {
                text: Icons.special
                fill: 1
                color: Theme.c.on_primary
            }
        }

        Column {
            id: list

            width: root.width
            spacing: Math.round(Style.pad / 2)
            opacity: root.special === "" ? 1 : 0.5

            Behavior on opacity {
                Anim {}
            }

            Repeater {
                id: slotItems

                model: root.slots

                BarPill {
                    id: slot

                    required property var modelData

                    readonly property var workspace: slot.modelData.workspace
                    readonly property bool active: slot.modelData.id === root.activeId
                    readonly property bool marked: slot.active && root.monitorFocused
                    readonly property var windows: slot.workspace ? slot.workspace.toplevels.values.slice(0, 4) : []

                    width: root.width
                    hpad: Style.padding.small

                    onClicked: {
                        if (slot.marked)
                            Hypr.toggleSpecial("scratch");
                        else
                            Hypr.focusWorkspace(slot.modelData.id);
                    }

                    StyledText {
                        text: slot.modelData.id
                        font.bold: slot.active
                        color: {
                            if (slot.marked)
                                return Theme.c.on_primary;
                            if (slot.workspace?.urgent)
                                return Theme.c.error;
                            return slot.workspace ? Theme.c.on_surface : Theme.c.on_surface_dim;
                        }
                    }

                    Repeater {
                        model: slot.windows

                        Glyph {
                            required property var modelData

                            text: Icons.app(Hypr.appId(modelData))
                            font.pixelSize: Style.iconSizes.small
                            color: slot.marked ? Theme.c.on_primary : Theme.c.on_surface_dim
                        }
                    }
                }
            }
        }
    }
}
