pragma Singleton

// Backlight, through brightnessctl.
//
// There is no Wayland protocol for this and no D-Bus service worth depending
// on, so the shell shells out, exactly as the Hyprland media keys do
// (conf.d/40-binds.lua). A machine with no backlight makes brightnessctl exit
// non-zero, which sets `available` false and removes the module from the bar.
//
// brightnessctl -m prints one comma-separated line:
//   intel_backlight,backlight,96,10%,960

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool available: false
    property int percent: 0

    signal changed

    function set(value: int): void {
        const clamped = Math.max(1, Math.min(100, Math.round(value)));
        apply.command = ["brightnessctl", "-e4", "-n2", "set", clamped + "%"];
        apply.running = true;
    }

    function add(delta: int): void {
        root.set(root.percent + delta);
    }

    function refresh(): void {
        query.running = true;
    }

    Process {
        id: query

        command: ["brightnessctl", "-m"]
        running: true

        stdout: StdioCollector {
            onStreamFinished: {
                const line = this.text.trim().split("\n")[0] || "";
                const fields = line.split(",");
                if (fields.length < 4) {
                    root.available = false;
                    return;
                }
                root.available = true;
                root.percent = parseInt(fields[3].replace("%", ""), 10) || 0;
            }
        }

        onExited: (code, status) => {
            if (code !== 0)
                root.available = false;
        }
    }

    Process {
        id: apply

        onExited: (code, status) => {
            root.refresh();
            root.changed();
        }
    }
}
