pragma Singleton

// Game mode: Hyprland's animations, blur and shadows off and windows fully
// opaque, for as long as it is on. Turning it off reloads the configuration
// rather than restoring values, since the theme owns them; any reload,
// including a theme change, therefore ends it, and the state is read back
// from Hyprland after each one rather than kept here.

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

Singleton {
    id: root

    property bool enabled: false

    function setEnabled(on: bool): void {
        if (!on)
            Quickshell.execDetached(["hyprctl", "reload", "config-only"]);
        else if (Hyprland.usingLua)
            Quickshell.execDetached(["hyprctl", "eval", "hl.config({ animations = { enabled = false }, decoration = { blur = { enabled = false }, shadow = { enabled = false }, active_opacity = 1, inactive_opacity = 1 } })"]);
        else
            Quickshell.execDetached(["hyprctl", "--batch", "keyword animations:enabled 0; keyword decoration:blur:enabled 0; keyword decoration:shadow:enabled 0; keyword decoration:active_opacity 1; keyword decoration:inactive_opacity 1"]);
        root.enabled = on;
    }

    // The configuration always enables animations (conf.d/35-behaviour.lua),
    // so their being off means game mode.
    Process {
        id: read

        command: ["hyprctl", "getoption", "animations:enabled", "-j"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: root.enabled = !(JSON.parse(this.text || "{}").bool ?? true)
        }
    }

    Connections {
        target: Hyprland

        function onRawEvent(event: var): void {
            if (event.name === "configreloaded")
                read.running = true;
        }
    }
}
