pragma Singleton

// Hyprland, with one wrinkle handled in one place.
//
// othala configures Hyprland in Lua (SPECS.md §8), and Hyprland's dispatch IPC
// takes Lua expressions in that mode rather than the legacy `dispatcher args`
// strings. Quickshell reports which is in use through Hyprland.usingLua, so
// every dispatch in the shell goes through here and carries both forms.

import QtQuick
import Quickshell
import Quickshell.Hyprland

Singleton {
    id: root

    readonly property var workspaces: Hyprland.workspaces
    readonly property var focusedWorkspace: Hyprland.focusedWorkspace
    readonly property var activeToplevel: Hyprland.activeToplevel

    // Title of the focused window, or an empty string when nothing is focused.
    readonly property string activeTitle: root.activeToplevel ? root.activeToplevel.title : ""

    function dispatch(lua: string, legacy: string): void {
        Hyprland.dispatch(Hyprland.usingLua ? lua : legacy);
    }

    function focusWorkspace(id: int): void {
        root.dispatch("hl.dsp.focus({ workspace = " + id + " })", "workspace " + id);
    }

    function exit(): void {
        root.dispatch("hl.dsp.exit()", "exit");
    }
}
