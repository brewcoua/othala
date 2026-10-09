pragma Singleton

// Audio spectrum from cava, for the visualiser: `values` holds `bars` levels
// from 0 to 1, lowest frequency first, at 60 frames a second.
//
// cava runs only while something sets `active`, and reads its configuration
// from standard input, so no file is written for it. Without cava installed,
// `values` stays empty and the visualiser draws nothing.
//
// `bpm` is a rough tempo from the bass: a beat is a frame whose low bars
// jump well above their recent average, and the tempo is the median gap
// between the last few beats. It starts at 120 and only follows the music
// once a few beats have been heard.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool active: false
    property bool available: false
    readonly property int bars: 48
    property var values: []
    property real bpm: 120

    property real bass: 0
    property real lastBeat: 0
    property var gaps: []

    function listen(values: var): void {
        root.values = values;
        const low = (values[0] + values[1] + values[2] + values[3]) / 4;
        const now = Date.now();
        if (low > 0.25 && low > root.bass * 1.35 && now - root.lastBeat > 300) {
            const gap = now - root.lastBeat;
            root.lastBeat = now;
            if (gap < 1500) {
                root.gaps = root.gaps.concat([gap]).slice(-8);
                if (root.gaps.length >= 4) {
                    const sorted = root.gaps.slice().sort((a, b) => a - b);
                    root.bpm = 60000 / sorted[Math.floor(sorted.length / 2)];
                }
            }
        }
        root.bass = root.bass * 0.9 + low * 0.1;
    }

    readonly property string config: ["[general]", "bars = " + root.bars, "framerate = 60", "autosens = 1", "[output]", "method = raw", "raw_target = /dev/stdout", "data_format = ascii", "ascii_max_range = 100", "bar_delimiter = 59", "frame_delimiter = 10", "[smoothing]", "monstercat = 1", "noise_reduction = 60"].join("\n")

    Process {
        command: ["sh", "-c", "command -v cava"]
        running: true
        onExited: code => root.available = code === 0
    }

    Process {
        running: root.active && root.available
        command: ["sh", "-c", "printf '%s\\n' \"$0\" | exec cava -p /dev/stdin", root.config]
        stdout: SplitParser {
            onRead: line => root.listen(line.split(";").filter(s => s !== "").map(n => Number(n) / 100))
        }
        onRunningChanged: {
            if (!running)
                root.values = [];
        }
    }
}
