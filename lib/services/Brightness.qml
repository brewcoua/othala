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
// sets the value at once and sends only where it settles. `set` gives every
// DDC monitor the same value and reads back the first one's; the displays
// page lists them in `ddc` (after `scan()`) and sets each with `setDisplay`.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool available: false
    property int percent: 0
    property bool backlight: false
    // { num, name, percent } per monitor ddcutil answers for, once scanned.
    // Used by `set` only when there is no backlight.
    property var ddc: []
    // Display numbers with a value waiting to be sent.
    property var unsent: []
    property int readAt: 0

    signal changed

    function set(value: int): void {
        const clamped = Math.max(1, Math.min(100, Math.round(value)));
        if (!root.backlight && root.ddc.length > 0) {
            root.percent = clamped;
            root.ddc = root.ddc.map(d => Object.assign({}, d, {
                "percent": clamped
            }));
            root.unsent = root.ddc.map(d => d.num);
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

    // One monitor of `ddc`, by its display number.
    function setDisplay(num: string, value: int): void {
        const clamped = Math.max(1, Math.min(100, Math.round(value)));
        root.ddc = root.ddc.map(d => d.num === num ? Object.assign({}, d, {
                "percent": clamped
            }) : d);
        if (!root.backlight && num === root.ddc[0]?.num) {
            root.percent = clamped;
            root.changed();
        }
        if (!root.unsent.includes(num))
            root.unsent = root.unsent.concat([num]);
        settle.restart();
    }

    function refresh(): void {
        query.running = true;
    }

    // Looks for DDC monitors even where there is a backlight.
    function scan(): void {
        root.refresh();
        if (!detect.running)
            detect.running = true;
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
                root.backlight = true;
                root.percent = parseInt(fields[3].replace("%", ""), 10) || 0;
            }
        }

        onExited: (code, status) => {
            if (code !== 0) {
                root.backlight = false;
                if (!detect.running)
                    detect.running = true;
            }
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
                // "Display 1", then indented lines, among them
                // "   Monitor:   DEL:DELL U2720Q:ABC123". Matched block by
                // block rather than split on a lookahead: Qt's JS engine
                // drops a character at each zero-width split point.
                root.ddc = (this.text.match(/^Display \d+(\n[ \t].*)*/gm) ?? []).map(b => ({
                            "num": b.match(/^Display (\d+)/)[1],
                            "name": b.match(/^\s*Monitor:\s*[^:\n]*:([^:\n]*)/m)?.[1].trim() || "Display " + b.match(/^Display (\d+)/)[1],
                            "percent": 0
                        }));
                root.readAt = 0;
                if (root.ddc.length > 0)
                    read.running = true;
            }
        }
    }

    Process {
        id: read

        command: ["ddcutil", "-d", root.ddc[root.readAt]?.num ?? "1", "getvcp", "10", "--brief"]

        stdout: StdioCollector {
            onStreamFinished: {
                const m = this.text.match(/VCP 10 C (\d+) (\d+)/);
                if (m === null)
                    return;
                const percent = Math.round(100 * Number(m[1]) / Math.max(1, Number(m[2])));
                root.ddc = root.ddc.map((d, i) => i === root.readAt ? Object.assign({}, d, {
                        "percent": percent
                    }) : d);
                if (!root.backlight && root.readAt === 0) {
                    root.percent = percent;
                    root.available = true;
                }
            }
        }

        onExited: {
            // Next monitor; the bus takes one request at a time anyway.
            if (root.readAt + 1 < root.ddc.length) {
                root.readAt += 1;
                read.running = true;
            }
        }
    }

    Timer {
        id: settle

        interval: 200
        onTriggered: {
            for (const num of root.unsent)
                Quickshell.execDetached(["ddcutil", "-d", num, "setvcp", "10", String(root.ddc.find(d => d.num === num)?.percent ?? 0), "--noverify"]);
            root.unsent = [];
        }
    }
}
