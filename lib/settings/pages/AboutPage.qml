// About: what this machine is, which othala runs on it, whether a newer
// release exists, and what `othala doctor` finds. Everything is read when
// the page opens; nothing is written.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.lib
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.about
import qs.services

SettingsPage {
    id: root

    title: "About & updates"

    property var update: null
    property string updateError: ""
    property var report: null
    property string doctorError: ""

    readonly property string memory: {
        const kb = parseInt(meminfo.text.replace("MemTotal:", ""));
        return isNaN(kb) ? "" : (kb / 1048576).toFixed(1) + " GiB";
    }

    readonly property string hyprland: {
        try {
            return JSON.parse(hypr.text).version;
        } catch (e) {
            return "";
        }
    }

    // Only a VGA, 3D or display controller line, without its bus address
    // and class: "Advanced Micro Devices, Inc. [AMD/ATI] Navi 48 ...".
    readonly property var gpus: gpu.text.split("\n").filter(l => /VGA|3D|Display/.test(l)).map(l => l.replace(/^\S+ [^:]+: /, "").replace(/ \(rev \w+\)$/, ""))

    readonly property string machine: (vendor.text().trim() + " " + product.text().trim()).trim()

    // Keep in step with `terminal` in hypr's hyprland.lua. --hold leaves the
    // output readable when the update finishes.
    function runUpdate(): void {
        Quickshell.execDetached(["foot", "--hold", Othala.bin, "update"]);
    }

    function checkUpdate(): void {
        root.update = null;
        root.updateError = "";
        check.exec([Othala.bin, "self", "update", "--check", "--json"]);
    }

    function runDoctor(): void {
        root.report = null;
        root.doctorError = "";
        doctor.exec([Othala.bin, "doctor", "--json"]);
    }

    component Read: Process {
        property alias text: out.text

        running: true

        stdout: StdioCollector {
            id: out
        }
    }

    component Fact: ListItem {
        Layout.fillWidth: true
        visible: title !== ""
    }

    Read {
        id: kernel

        command: ["cat", "/proc/sys/kernel/osrelease"]
    }

    Read {
        id: cpu

        command: ["grep", "-m1", "model name", "/proc/cpuinfo"]
    }

    Read {
        id: meminfo

        command: ["grep", "-m1", "MemTotal", "/proc/meminfo"]
    }

    Read {
        id: hypr

        command: ["hyprctl", "version", "-j"]
    }

    Read {
        id: quickshell

        command: ["qs", "--version"]
    }

    Read {
        id: version

        command: [Othala.bin, "--version"]
    }

    // Absent on a machine without pciutils; the row then stays hidden.
    Read {
        id: gpu

        command: ["lspci"]
    }

    FileView {
        id: osRelease

        path: "/etc/os-release"
    }

    FileView {
        id: vendor

        path: "/sys/class/dmi/id/sys_vendor"
    }

    FileView {
        id: product

        path: "/sys/class/dmi/id/product_name"
    }

    Process {
        id: check

        stdout: StdioCollector {
            id: checked
        }

        stderr: StdioCollector {
            id: checkErrors
        }

        onExited: code => {
            if (code !== 0) {
                root.updateError = Othala.reason(checkErrors.text) || checkErrors.text.trim() || "The check failed.";
                return;
            }
            try {
                root.update = JSON.parse(checked.text);
            } catch (e) {
                root.updateError = "Unreadable answer.";
            }
        }
    }

    // doctor exits non-zero on a problem but still prints its report.
    Process {
        id: doctor

        stdout: StdioCollector {
            id: diagnosed
        }

        stderr: StdioCollector {
            id: doctorErrors
        }

        onExited: {
            try {
                root.report = JSON.parse(diagnosed.text);
            } catch (e) {
                root.doctorError = Othala.reason(doctorErrors.text) || "Unreadable report.";
            }
        }
    }

    SectionHeader {
        text: "System"
    }

    Fact {
        title: osRelease.text().match(/^PRETTY_NAME="?([^"\n]*)/m)?.[1] ?? ""
        subtitle: "Operating system"
    }

    Fact {
        title: root.machine
        subtitle: "Machine"
    }

    Fact {
        title: cpu.text.replace(/^[^:]*:\s*/, "").trim()
        subtitle: "Processor"
    }

    Fact {
        title: root.memory
        subtitle: "Memory"
    }

    Repeater {
        model: root.gpus

        Fact {
            required property string modelData

            title: modelData
            subtitle: "Graphics"
        }
    }

    Fact {
        title: kernel.text.trim()
        subtitle: "Kernel"
    }

    Fact {
        title: root.hyprland
        subtitle: "Hyprland"
    }

    Fact {
        // "Quickshell 0.3.2 (revision , distributed by Arch Linux)"
        title: quickshell.text.match(/\d+\.\d+\.\d+/)?.[0] ?? quickshell.text.trim()
        subtitle: "Quickshell"
    }

    SectionHeader {
        text: "othala"
    }

    Fact {
        title: version.text.trim()
        subtitle: "Command-line tool"

        Chip {
            text: "Check for updates"
            enabled: !check.running
            onClicked: root.checkUpdate()
        }
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: check.running || root.update !== null || root.updateError !== ""
        wrapMode: Text.Wrap
        color: root.updateError !== "" ? Theme.c.error : Theme.c.on_surface_dim
        text: check.running ? "Checking..." : root.updateError !== "" ? root.updateError : root.update?.newer ? "othala " + root.update.latest + " is available." : "othala " + root.update?.current + " is the latest."
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.refresh
        title: "Update"
        subtitle: "Runs othala update in a terminal"
        onClicked: root.runUpdate()

        Glyph {
            text: Icons.external
        }
    }

    SectionHeader {
        text: "Doctor"

        Chip {
            text: doctor.running ? "Running..." : "Run doctor"
            enabled: !doctor.running
            onClicked: root.runDoctor()
        }
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: root.doctorError !== ""
        text: root.doctorError
        wrapMode: Text.Wrap
        color: Theme.c.error
    }

    Doctor {
        Layout.fillWidth: true
        visible: root.report !== null
        report: root.report ?? ({
                "sections": []
            })
    }
}
