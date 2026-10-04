pragma Singleton

// Monitors as Hyprland sees them, and live changes to them.
//
// Changes made here last until Hyprland reloads its config: making them
// stick is `othala display save`, which writes what Hyprland is running now
// into generated/hypr-monitors.lua. A Lua config takes them through
// `hyprctl eval`, a hyprlang one through `hyprctl keyword`.

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

Singleton {
    id: root

    // `hyprctl monitors all -j`, disabled outputs included.
    property var list: []
    property string error: ""

    function refresh(): void {
        query.running = true;
    }

    // "1920x1080@60.00Hz" as Hyprland lists modes, without the unit.
    function mode(m: var): string {
        return m.width + "x" + m.height + "@" + m.refreshRate.toFixed(2);
    }

    // `cfg`: { mode, x, y, scale, transform, disabled }.
    function apply(name: string, cfg: var): void {
        let command;
        if (Hyprland.usingLua) {
            const fields = cfg.disabled ? ["disabled = true"] : ["mode = \"" + cfg.mode + "\"", "position = \"" + cfg.x + "x" + cfg.y + "\"", "scale = \"" + cfg.scale + "\"", "transform = " + cfg.transform];
            command = ["hyprctl", "eval", "hl.monitor({ output = \"" + name + "\", " + fields.join(", ") + " })"];
        } else {
            const rule = cfg.disabled ? [name, "disable"] : [name, cfg.mode, cfg.x + "x" + cfg.y, cfg.scale, "transform", cfg.transform];
            command = ["hyprctl", "keyword", "monitor", rule.join(",")];
        }
        action.command = command;
        action.running = true;
    }

    function save(): void {
        action.command = [Themes.bin, "display", "save"];
        action.running = true;
    }

    function advanced(): void {
        Quickshell.execDetached(["nwg-displays"]);
    }

    Component.onCompleted: root.refresh()

    Connections {
        target: Hyprland

        function onRawEvent(event: HyprlandEvent): void {
            if (event.name.startsWith("monitor") || event.name === "configreloaded")
                root.refresh();
        }
    }

    Process {
        id: query

        command: ["hyprctl", "monitors", "all", "-j"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    root.list = JSON.parse(this.text);
                } catch (e) {
                    console.warn("astral: hyprctl monitors: " + e);
                }
            }
        }
    }

    Process {
        id: action

        stdout: StdioCollector {
            id: actionOut
        }
        stderr: StdioCollector {
            id: actionErrors
        }
        onExited: code => {
            // hyprctl exits 0 and says why on stdout; anything but "ok" failed.
            const said = actionOut.text.trim();
            root.error = code !== 0 ? (actionErrors.text.trim() || said) : (said === "" || said === "ok" ? "" : said);
            root.refresh();
        }
    }
}
