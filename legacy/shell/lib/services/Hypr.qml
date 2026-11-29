pragma Singleton

// Hyprland, with one wrinkle handled in one place.
//
// othala configures Hyprland in Lua, and Hyprland's dispatch IPC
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
    readonly property var focusedMonitor: Hyprland.focusedMonitor
    readonly property var toplevels: Hyprland.toplevels

    function monitorFor(screen: var): var {
        return screen ? Hyprland.monitorFor(screen) : null;
    }

    // Title of the focused window, or an empty string when nothing is focused.
    readonly property string activeTitle: root.activeToplevel ? root.activeToplevel.title : ""

    // The special workspace shown on a monitor, without its "special:"
    // prefix, or an empty string.
    function special(monitor: var): string {
        const name = monitor?.lastIpcObject?.specialWorkspace?.name ?? "";
        return name.startsWith("special:") ? name.slice(8) : name;
    }

    // A window's application id: the Wayland app id, or Hyprland's class
    // until the toplevel is mapped.
    function appId(toplevel: var): string {
        return toplevel?.wayland?.appId || toplevel?.lastIpcObject?.class || "";
    }

    // Quickshell keeps the lists current from events, but not the IPC
    // objects behind them: a window's class and a monitor's special
    // workspace are only read on a refresh.
    Connections {
        target: Hyprland

        function onRawEvent(event: var): void {
            const name = event.name;
            if (["openwindow", "closewindow", "movewindowv2", "windowtitlev2"].includes(name))
                Hyprland.refreshToplevels();
            else if (name === "activespecialv2" || name === "focusedmonv2")
                Hyprland.refreshMonitors();
        }
    }

    // The `hyprctl` argv for one action, in the form the config in use takes.
    function ctl(lua: var, legacy: var): var {
        return ["hyprctl"].concat(Hyprland.usingLua ? lua : legacy);
    }

    function dispatch(lua: string, legacy: string): void {
        Hyprland.dispatch(Hyprland.usingLua ? lua : legacy);
    }

    function focusWorkspace(id: int): void {
        root.dispatch("hl.dsp.focus({ workspace = " + id + " })", "workspace " + id);
    }

    function toggleSpecial(name: string): void {
        root.dispatch("hl.dsp.workspace.toggle_special(\"" + name + "\")", "togglespecialworkspace " + name);
    }

    // Windows by their Hyprland address, as HyprlandToplevel.address gives it
    // (hexadecimal, without the 0x).
    function focusWindow(address: string): void {
        root.dispatch("hl.dsp.focus({ window = \"address:0x" + address + "\" })", "focuswindow address:0x" + address);
    }

    // Moves a window without following it there.
    function moveWindow(address: string, workspace: int): void {
        root.dispatch("hl.dsp.window.move({ workspace = " + workspace + ", follow = false, window = \"address:0x" + address + "\" })", "movetoworkspacesilent " + workspace + ",address:0x" + address);
    }

    function exit(): void {
        root.dispatch("hl.dsp.exit()", "exit");
    }
}
