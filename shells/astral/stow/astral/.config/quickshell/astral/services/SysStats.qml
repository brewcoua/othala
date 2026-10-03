pragma Singleton

// CPU, memory and disk usage, for the dashboard. Polled only while something
// sets `active`, so a closed dashboard costs nothing.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool active: false

    property real cpu: 0
    property real memory: 0
    property real memoryUsed: 0
    property real memoryTotal: 0
    property real disk: 0
    property real diskUsed: 0
    property real diskTotal: 0

    property var lastCpu: null

    Timer {
        interval: 2000
        running: root.active
        repeat: true
        triggeredOnStart: true
        onTriggered: {
            stat.reload();
            meminfo.reload();
            df.running = true;
        }
    }

    FileView {
        id: stat

        path: "/proc/stat"
        onLoaded: {
            const t = this.text().split("\n")[0].trim().split(/\s+/).slice(1).map(Number);
            const idle = t[3] + t[4];
            const total = t.reduce((a, b) => a + b, 0);
            if (root.lastCpu !== null && total > root.lastCpu.total)
                root.cpu = 1 - (idle - root.lastCpu.idle) / (total - root.lastCpu.total);
            root.lastCpu = {
                "idle": idle,
                "total": total
            };
        }
    }

    FileView {
        id: meminfo

        path: "/proc/meminfo"
        onLoaded: {
            const kb = key => Number((this.text().match(new RegExp("^" + key + ":\\s+(\\d+)", "m")) || [0, 0])[1]) * 1024;
            root.memoryTotal = kb("MemTotal");
            root.memoryUsed = root.memoryTotal - kb("MemAvailable");
            root.memory = root.memoryTotal > 0 ? root.memoryUsed / root.memoryTotal : 0;
        }
    }

    Process {
        id: df

        command: ["df", "--block-size=1", "--output=size,used", "/"]
        stdout: StdioCollector {
            onStreamFinished: {
                const [size, used] = this.text.trim().split("\n")[1].trim().split(/\s+/).map(Number);
                root.diskTotal = size;
                root.diskUsed = used;
                root.disk = size > 0 ? used / size : 0;
            }
        }
    }
}
