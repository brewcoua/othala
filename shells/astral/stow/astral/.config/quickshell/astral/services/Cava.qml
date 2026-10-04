pragma Singleton

// Audio spectrum from cava, for the visualiser: `values` holds `bars` levels
// from 0 to 1, lowest frequency first, at 60 frames a second.
//
// cava runs only while something sets `active`, and reads its configuration
// from standard input, so no file is written for it. Without cava installed,
// `values` stays empty and the visualiser draws nothing.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool active: false
    property bool available: false
    readonly property int bars: 48
    property var values: []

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
            onRead: line => root.values = line.split(";").filter(s => s !== "").map(n => Number(n) / 100)
        }
        onRunningChanged: {
            if (!running)
                root.values = [];
        }
    }
}
