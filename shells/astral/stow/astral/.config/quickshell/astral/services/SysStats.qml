pragma Singleton

// CPU, memory, GPU and disk usage, CPU and GPU temperatures, network
// throughput, uptime, load and the busiest processes, for the dashboard. Polled only while something sets `active`, so a closed
// dashboard costs nothing.
//
// Temperatures and AMD GPU load come from hwmon, whose numbering changes
// between boots, so `sensors` themes the files up once by driver name. With
// two amdgpu cards (a desktop's iGPU beside its dGPU) the one with the most
// VRAM is the one worth watching. NVIDIA keeps both behind nvidia-smi.
//
// The busiest processes come from top's second pass: ps's %CPU and top's
// first pass both average over each process's whole life.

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
    // Degrees Celsius; 0 where there is no sensor.
    property real cpuTemp: 0
    property string cpuName: ""
    property string gpuName: ""
    property bool hasGpu: false
    property real gpu: 0
    property real gpuTemp: 0
    // Bytes per second, over every interface but loopback.
    property real netDown: 0
    property real netUp: 0
    // Bytes since boot, every interface but loopback.
    property real netReceived: 0
    property real netSent: 0
    property real uptime: 0
    property var load: [0, 0, 0]
    // The three busiest, as {name, cpu} with cpu in percent of one core.
    property var processes: []

    // The last minute of samples, oldest first.
    readonly property int historyLength: 30
    property var cpuHistory: []
    property var gpuHistory: []
    property var downHistory: []
    property var upHistory: []

    property string cpuTempPath: ""
    property string gpuPath: ""
    property bool nvidia: false

    property var lastCpu: null
    property var lastNet: null

    function pushed(history: var, value: real): var {
        return history.concat([value]).slice(-root.historyLength);
    }

    Timer {
        interval: 2000
        running: root.active
        repeat: true
        triggeredOnStart: true
        onTriggered: {
            stat.reload();
            meminfo.reload();
            df.running = true;
            netdev.reload();
            uptimeFile.reload();
            loadavg.reload();
            top.running = true;
            if (root.cpuTempPath !== "")
                cpuTempFile.reload();
            if (root.gpuPath !== "") {
                gpuBusyFile.reload();
                gpuTempFile.reload();
            }
            if (root.nvidia)
                nvidiaSmi.running = true;
        }
    }

    FileView {
        id: stat

        path: "/proc/stat"
        onLoaded: {
            const t = this.text().split("\n")[0].trim().split(/\s+/).slice(1).map(Number);
            const idle = t[3] + t[4];
            const total = t.reduce((a, b) => a + b, 0);
            if (root.lastCpu !== null && total > root.lastCpu.total) {
                root.cpu = 1 - (idle - root.lastCpu.idle) / (total - root.lastCpu.total);
                root.cpuHistory = root.pushed(root.cpuHistory, root.cpu);
            }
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

    FileView {
        id: netdev

        path: "/proc/net/dev"
        onLoaded: {
            let rx = 0, tx = 0;
            for (const line of this.text().split("\n").slice(2)) {
                const [name, rest] = line.split(":");
                if (rest === undefined || name.trim() === "lo")
                    continue;
                const f = rest.trim().split(/\s+/).map(Number);
                rx += f[0];
                tx += f[8];
            }
            const now = Date.now();
            if (root.lastNet !== null && now > root.lastNet.time) {
                const seconds = (now - root.lastNet.time) / 1000;
                root.netDown = Math.max(0, rx - root.lastNet.rx) / seconds;
                root.netUp = Math.max(0, tx - root.lastNet.tx) / seconds;
                root.downHistory = root.pushed(root.downHistory, root.netDown);
                root.upHistory = root.pushed(root.upHistory, root.netUp);
            }
            root.netReceived = rx;
            root.netSent = tx;
            root.lastNet = {
                "rx": rx,
                "tx": tx,
                "time": now
            };
        }
    }

    FileView {
        id: uptimeFile

        path: "/proc/uptime"
        onLoaded: root.uptime = Number(this.text().split(" ")[0])
    }

    FileView {
        id: loadavg

        path: "/proc/loadavg"
        onLoaded: root.load = this.text().split(" ").slice(0, 3).map(Number)
    }

    // A process line is PID USER PR NI VIRT RES SHR S %CPU %MEM TIME+ COMMAND,
    // and the command may hold spaces.
    Process {
        id: top

        command: ["top", "-b", "-n", "2", "-d", "0.5", "-o", "%CPU", "-w", "512"]
        stdout: StdioCollector {
            onStreamFinished: {
                const pass = this.text.split(/^top - /m).pop();
                root.processes = pass.split("\n").map(l => l.trim().split(/\s+/)).filter(f => f.length >= 12 && /^\d+$/.test(f[0]) && f[11] !== "top").slice(0, 5).map(f => ({
                            "name": f.slice(11).join(" "),
                            "cpu": Number(f[8]),
                            "memory": Number(f[9])
                        }));
            }
        }
    }

    // Prints `model <cpu name>`, `cpu <file>`, `amd <vram> <hwmon dir> <name>`
    // per card and `nvidia <name>`.
    Process {
        id: sensors

        command: ["sh", "-c", "grep -m1 'model name' /proc/cpuinfo | sed 's/.*: /model /'; for h in /sys/class/hwmon/hwmon*; do case $(cat $h/name) in k10temp|coretemp|zenpower) echo cpu $h/temp1_input ;; amdgpu) d=$(readlink -f $h/device); echo amd $(cat $h/device/mem_info_vram_total 2>/dev/null || echo 0) $h $(lspci -mm -s ${d##*/} 2>/dev/null | awk -F'\"' '{print $6}' | sed -E 's/.*\\[(.*)\\].*/\\1/') ;; esac; done; command -v nvidia-smi >/dev/null && echo nvidia $(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: {
                const lines = this.text.trim().split("\n").map(l => l.split(" "));
                root.cpuName = (lines.find(l => l[0] === "model") ?? []).slice(1).join(" ").replace(/ \d+-Core Processor$/, "");
                const cpu = lines.find(l => l[0] === "cpu");
                if (cpu)
                    root.cpuTempPath = cpu[1];
                const amd = lines.filter(l => l[0] === "amd").sort((a, b) => Number(b[1]) - Number(a[1]))[0];
                if (amd) {
                    root.gpuPath = amd[2];
                    root.gpuName = amd.slice(3).join(" ");
                }
                const nvidia = lines.find(l => l[0] === "nvidia");
                root.nvidia = !amd && !!nvidia;
                if (root.nvidia)
                    root.gpuName = nvidia.slice(1).join(" ");
                root.hasGpu = !!amd || root.nvidia;
            }
        }
    }

    FileView {
        id: cpuTempFile

        path: root.cpuTempPath
        onLoaded: root.cpuTemp = Number(this.text()) / 1000
    }

    FileView {
        id: gpuBusyFile

        path: root.gpuPath === "" ? "" : root.gpuPath + "/device/gpu_busy_percent"
        onLoaded: {
            root.gpu = Number(this.text()) / 100;
            root.gpuHistory = root.pushed(root.gpuHistory, root.gpu);
        }
    }

    // temp1 is the edge sensor, which every amdgpu card has.
    FileView {
        id: gpuTempFile

        path: root.gpuPath === "" ? "" : root.gpuPath + "/temp1_input"
        onLoaded: root.gpuTemp = Number(this.text()) / 1000
    }

    Process {
        id: nvidiaSmi

        command: ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"]
        stdout: StdioCollector {
            onStreamFinished: {
                const [use, temp] = this.text.trim().split("\n")[0].split(",").map(Number);
                root.gpu = use / 100;
                root.gpuHistory = root.pushed(root.gpuHistory, root.gpu);
                root.gpuTemp = temp;
            }
        }
    }
}
