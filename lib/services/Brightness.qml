pragma Singleton

// Brightness: a laptop's backlight through brightnessctl, else external
// monitors over DDC/CI through ddcutil.
//
// There is no Wayland protocol for this and no D-Bus service worth depending
// on, so the shell shells out. brightnessctl is asked for the backlight
// class only: unasked, on a machine without one it picks the first LED it
// finds, such as num lock, and reports it at 100%. With no backlight and no
// ddcutil (or no monitor that answers it), `available` stays false and the
// slider is hidden.
//
// brightnessctl -m prints one comma-separated line:
//   intel_backlight,backlight,96,10%,960
// ddcutil getvcp 10 --brief prints:
//   VCP 10 C 50 100
//
// ddcutil takes a good fraction of a second per monitor, so a slider drag
// sets the value at once and sends only where it settles; every monitor
// gets the same value, and the first one's is the one read back.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool available: false
    property int percent: 0
    // ddcutil display numbers; empty while the backlight is used.
    property var displays: []

    signal changed

    function set(value: int): void {
        const clamped = Math.max(1, Math.min(100, Math.round(value)));
        if (root.displays.length > 0) {
            root.percent = clamped;
            root.changed();
            settle.restart();
        } else {
            apply.command = ["brightnessctl", "-c", "backlight", "-e4", "-n2", "set", clamped + "%"];
            apply.running = true;
        }
    }

    function add(delta: int): void {
        root.set(root.percent + delta);
    }

    function refresh(): void {
        query.running = true;
    }

    Process {
        id: query

        command: ["brightnessctl", "-m", "-c", "backlight"]
        running: true

        stdout: StdioCollector {
            onStreamFinished: {
                const fields = (this.text.trim().split("\n")[0] || "").split(",");
                if (fields.length < 4)
                    return;
                root.available = true;
                root.percent = parseInt(fields[3].replace("%", ""), 10) || 0;
            }
        }

        onExited: (code, status) => {
            if (code !== 0)
                detect.running = true;
        }
    }

    Process {
        id: apply

        onExited: (code, status) => {
            root.refresh();
            root.changed();
        }
    }

    Process {
        id: detect

        command: ["ddcutil", "detect", "--brief"]

        stdout: StdioCollector {
            onStreamFinished: {
                root.displays = (this.text.match(/^Display \d+/gm) ?? []).map(m => m.split(" ")[1]);
                if (root.displays.length > 0)
                    read.running = true;
            }
        }
    }

    Process {
        id: read

        command: ["ddcutil", "-d", root.displays[0] ?? "1", "getvcp", "10", "--brief"]

        stdout: StdioCollector {
            onStreamFinished: {
                const m = this.text.match(/VCP 10 C (\d+) (\d+)/);
                if (m === null)
                    return;
                root.percent = Math.round(100 * Number(m[1]) / Math.max(1, Number(m[2])));
                root.available = true;
            }
        }
    }

    Timer {
        id: settle

        interval: 200
        onTriggered: {
            if (send.running) {
                settle.restart();
                return;
            }
            // Display numbers are digits and the value an int, so the
            // script is safe to build by hand.
            send.command = ["sh", "-c", root.displays.map(d => "ddcutil -d " + d + " setvcp 10 " + root.percent + " --noverify &").join(" ") + " wait"];
            send.running = true;
        }
    }

    Process {
        id: send
    }
}
