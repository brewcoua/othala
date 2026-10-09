pragma Singleton

// Monitors as Hyprland sees them, and live changes to them.
//
// Changes made here last until Hyprland reloads its config: making them
// stick is `othala display save`, which writes what Hyprland is running now
// into generated/hypr-monitors.lua. A Lua config takes them through
// `hyprctl eval`, a hyprlang one through `hyprctl keyword`.
//
// The primary is not Hyprland's to know: `othala display primary` keeps it
// in display.json, read here, and XWayland is told so X11 games agree.

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import qs.lib

Singleton {
    id: root

    // `hyprctl monitors all -j`, disabled outputs included.
    property var list: []
    // `hyprctl workspacerules -j`.
    property var rules: []
    property string error: ""

    // The output the displays settings have selected, whose frame they
    // light up; "" while they are shut.
    property string selected: ""

    readonly property string primary: {
        try {
            return JSON.parse(display.text()).primary ?? "";
        } catch (e) {
            return "";
        }
    }

    // nwg-displays' save, which loads after othala's and so wins on reload.
    readonly property string nwgPath: Quickshell.env("HOME") + "/.config/hypr/monitors.lua"
    property bool nwgLayout: false

    // Every monitor shows its name while this is on.
    property bool identify: false

    // After an apply: the layout before it, put back unless kept in time.
    property bool confirming: false
    property int countdown: 0
    property var snapshot: []
    // What that apply sent, saved once kept.
    property var applied: []

    readonly property var colourPresets: ["auto", "srgb", "wide", "edid", "hdr", "hdredid", "dcip3", "dp3", "adobe"]

    function refresh(): void {
        query.running = true;
        rulesQuery.running = true;
        nwgCheck.running = true;
    }

    // "1920x1080@60.00Hz" as Hyprland lists modes, without the unit.
    function mode(m: var): string {
        return m.width + "x" + m.height + "@" + m.refreshRate.toFixed(2);
    }

    // What `applyAll` takes for one monitor, as it runs now.
    function cfgOf(m: var): var {
        return {
            "name": m.name,
            "disabled": m.disabled,
            // A disabled output reports no mode; turned on, it takes its best.
            "mode": m.width > 0 ? root.mode(m) : "preferred",
            "x": m.x,
            "y": m.y,
            "scale": m.scale,
            "transform": m.transform,
            "mirror": m.mirrorOf && m.mirrorOf !== "none" ? m.mirrorOf : "",
            "vrr": m.vrr ?? false,
            "bitdepth": (m.currentFormat ?? "").includes("2101010") ? 10 : 8,
            "cm": m.colorManagementPreset ?? "srgb",
            "sdrbrightness": m.sdrBrightness ?? 1,
            "sdrsaturation": m.sdrSaturation ?? 1,
            "sdr_min_luminance": m.sdrMinLuminance ?? 0.2,
            "sdr_max_luminance": m.sdrMaxLuminance ?? 80,
            "icc": ""
        };
    }

    function luaRule(c: var): string {
        const out = "output = " + JSON.stringify(c.name);
        if (c.disabled)
            return "hl.monitor({ " + out + ", disabled = true })";
        // `hl.monitor` merges into the output's rule, so a `disabled = true`
        // from before stays unless undone.
        const f = [out, "disabled = false", "mode = " + JSON.stringify(c.mode), "position = \"" + c.x + "x" + c.y + "\"", "scale = " + c.scale, "transform = " + c.transform, "vrr = " + (c.vrr ? 1 : 0), "bitdepth = " + c.bitdepth, "cm = " + JSON.stringify(c.cm), "sdrbrightness = " + c.sdrbrightness, "sdrsaturation = " + c.sdrsaturation, "sdr_min_luminance = " + c.sdr_min_luminance, "sdr_max_luminance = " + c.sdr_max_luminance];
        if (c.mirror !== "")
            f.push("mirror = " + JSON.stringify(c.mirror));
        if (c.icc !== "")
            f.push("icc = " + JSON.stringify(c.icc));
        return "hl.monitor({ " + f.join(", ") + " })";
    }

    function keywordRule(c: var): string {
        if (c.disabled)
            return "keyword monitor " + c.name + ",disable";
        const r = [c.name, c.mode, c.x + "x" + c.y, c.scale, "transform", c.transform, "vrr", c.vrr ? 1 : 0, "bitdepth", c.bitdepth, "cm", c.cm, "sdrbrightness", c.sdrbrightness, "sdrsaturation", c.sdrsaturation, "sdr_min_luminance", c.sdr_min_luminance, "sdr_max_luminance", c.sdr_max_luminance];
        if (c.mirror !== "")
            r.push("mirror", c.mirror);
        if (c.icc !== "")
            r.push("icc", c.icc);
        return "keyword monitor " + r.join(",");
    }

    // Every monitor at once: a drag moves them relative to each other, and
    // one at a time would pass through overlapping layouts.
    function run(cfgs: var): void {
        action.command = Hypr.ctl(["eval", cfgs.map(root.luaRule).join("\n")], ["--batch", cfgs.map(root.keywordRule).join(";")]);
        action.running = true;
    }

    // Applies, then puts the old layout back unless `keep()` comes within
    // the countdown: a mode the panel cannot show leaves no way to click.
    function applyAll(cfgs: var): void {
        if (!root.confirming)
            root.snapshot = root.list.map(root.cfgOf);
        root.applied = cfgs;
        root.run(cfgs);
        root.countdown = 15;
        root.confirming = true;
        confirmTimer.restart();
    }

    // Kept is saved: any Hyprland reload, a theme change among them, would
    // otherwise put back the last saved layout.
    function keep(): void {
        confirmTimer.stop();
        root.confirming = false;
        const icc = {};
        for (const c of root.applied) {
            if (c.icc !== "")
                icc[c.name] = c.icc;
        }
        root.save(icc);
    }

    function revert(): void {
        confirmTimer.stop();
        root.confirming = false;
        root.run(root.snapshot);
    }

    function setPrimary(name: string): void {
        Othala.request(["display", "primary", name], root.settled);
    }

    function bindWorkspace(ws: string, output: string): void {
        action.command = Hypr.ctl(["eval", "hl.workspace_rule({ workspace = " + JSON.stringify(ws) + ", monitor = " + JSON.stringify(output) + ", default = true })"], ["keyword", "workspace", ws + ",monitor:" + output + ",default:true"]);
        action.running = true;
        Hypr.dispatch("hl.dsp.workspace.move({ workspace = " + JSON.stringify(ws) + ", monitor = " + JSON.stringify(output) + " })", "moveworkspacetomonitor " + ws + " " + output);
    }

    // Hyprland cannot drop a rule live: save without it, then reload.
    function unbindWorkspace(ws: string): void {
        Othala.request(["display", "save", "--unbind", ws], error => {
            if (error === "") {
                action.command = ["hyprctl", "reload"];
                action.running = true;
            } else {
                root.settled(error);
            }
        });
    }

    // Through hyprctl rather than Hypr.dispatch, so the list follows.
    function dpms(name: string, on: bool): void {
        const how = on ? "on" : "off";
        action.command = Hypr.ctl(["dispatch", "hl.dsp.dpms({ action = \"" + how + "\", monitor = " + JSON.stringify(name) + " })"], ["dispatch", "dpms", how, name]);
        action.running = true;
    }

    // `icc`: { output: path }, which Hyprland does not report back.
    function save(icc: var): void {
        const flags = Object.keys(icc ?? {}).filter(k => icc[k] !== "").map(k => "--icc=" + k + "=" + icc[k]);
        Othala.request(["display", "save"].concat(flags), root.settled);
    }

    // What a CLI request leaves behind, as `action` does for hyprctl.
    function settled(error: string): void {
        root.error = error;
        root.refresh();
    }

    function removeNwgLayout(): void {
        action.command = ["sh", "-c", "rm -f -- \"$1\" && hyprctl reload", "sh", root.nwgPath];
        action.running = true;
    }

    function showIdentify(): void {
        root.identify = true;
        identifyTimer.restart();
    }

    function advanced(): void {
        Quickshell.execDetached(["nwg-displays"]);
    }

    Component.onCompleted: root.refresh()

    // XWayland forgets its primary when it restarts, and the shell starts
    // with every session.
    onPrimaryChanged: {
        if (root.primary !== "")
            Quickshell.execDetached(["xrandr", "--output", root.primary, "--primary"]);
    }

    Connections {
        target: Hyprland

        function onRawEvent(event: HyprlandEvent): void {
            if (event.name.startsWith("monitor") || event.name === "configreloaded")
                root.refresh();
        }
    }

    Timer {
        id: confirmTimer

        interval: 1000
        repeat: true
        onTriggered: {
            root.countdown -= 1;
            if (root.countdown <= 0)
                root.revert();
        }
    }

    Timer {
        id: identifyTimer

        interval: 3000
        onTriggered: root.identify = false
    }

    FileView {
        id: display

        path: Othala.stateDir + "/display.json"
        watchChanges: true
        printErrors: false
        onFileChanged: this.reload()
    }

    Process {
        id: nwgCheck

        command: ["test", "-e", root.nwgPath]
        onExited: code => root.nwgLayout = code === 0
    }

    Process {
        id: query

        command: ["hyprctl", "monitors", "all", "-j"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    root.list = JSON.parse(this.text);
                } catch (e) {
                    console.warn("othala: hyprctl monitors: " + e);
                }
            }
        }
    }

    Process {
        id: rulesQuery

        command: ["hyprctl", "workspacerules", "-j"]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    root.rules = JSON.parse(this.text);
                } catch (e) {
                    console.warn("othala: hyprctl workspacerules: " + e);
                }
            }
        }
    }

    Process {
        id: action

        stdout: StdioCollector {
            id: actionOut
        }
        stderr: StdioCollector {
            id: actionErrors
        }
        onExited: code => {
            // hyprctl exits 0 and says why on stdout; any line but "ok" failed.
            const said = actionOut.text.split("\n").map(l => l.trim()).filter(l => l !== "" && l !== "ok").join("\n");
            root.error = code !== 0 ? (actionErrors.text.trim() || said || "failed") : said;
            root.refresh();
        }
    }
}
