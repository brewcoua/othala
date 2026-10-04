pragma Singleton

// CPU, memory, GPU and disk usage, and CPU and GPU temperatures, for the
// dashboard. Polled only while something sets `active`, so a closed
// dashboard costs nothing.
//
// Temperatures and AMD GPU load come from hwmon, whose numbering changes
// between boots, so `sensors` looks the files up once by driver name. With
// two amdgpu cards (a desktop's iGPU beside its dGPU) the one with the most
// VRAM is the one worth watching. NVIDIA keeps both behind nvidia-smi.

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
    property bool hasGpu: false
    property real gpu: 0
    property real gpuTemp: 0

    property string cpuTempPath: ""
    property string gpuPath: ""
    property bool nvidia: false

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

    // Prints `cpu <file>`, `amd <vram> <hwmon dir>` per card and `nvidia`.
    Process {
        id: sensors

        command: ["sh", "-c", "for h in /sys/class/hwmon/hwmon*; do case $(cat $h/name) in k10temp|coretemp|zenpower) echo cpu $h/temp1_input ;; amdgpu) echo amd $(cat $h/device/mem_info_vram_total 2>/dev/null || echo 0) $h ;; esac; done; command -v nvidia-smi >/dev/null && echo nvidia"]
        running: true
        stdout: StdioCollector {
            onStreamFinished: {
                const lines = this.text.trim().split("\n").map(l => l.split(" "));
                const cpu = lines.find(l => l[0] === "cpu");
                if (cpu)
                    root.cpuTempPath = cpu[1];
                const amd = lines.filter(l => l[0] === "amd").sort((a, b) => Number(b[1]) - Number(a[1]))[0];
                if (amd)
                    root.gpuPath = amd[2];
                root.nvidia = !amd && lines.some(l => l[0] === "nvidia");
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
        onLoaded: root.gpu = Number(this.text()) / 100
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
                root.gpuTemp = temp;
            }
        }
    }
}
