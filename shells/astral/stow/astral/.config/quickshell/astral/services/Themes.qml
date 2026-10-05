pragma Singleton

// The theme catalogue, and the only place the shell runs the CLI.
//
// SPECS.md §4.3 keeps theme resolution out of the shell: matugen, scheme
// merging and override precedence live in the othala binary and nowhere
// else. The switcher still has to show what every theme would look like before
// it is applied, so the CLI writes the answer down — ~/.local/state/othala/themes.json,
// one fully resolved entry per theme, rebuilt by `othala theme index` and by
// every apply. Reading it here makes a preview a binding rather than a
// subprocess, over a file watched exactly the way Theme.qml watches theme.json.
//
// Applying is the other half. `othala theme use` writes theme.json, renders the
// fragments and fires the reload hooks, and the shell repaints through
// Theme.qml for free. The shell never writes a fragment itself.

import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io

Singleton {
    id: root

    readonly property string stateDir: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")) + "/othala"
    readonly property string catalogPath: root.stateDir + "/themes.json"

    // By path, not by name: a session started by greetd and uwsm never reads
    // .zshenv, so ~/.local/bin is not on the PATH qs inherits, and a bare
    // "othala" would fail to start without a word.
    readonly property string bin: Quickshell.env("HOME") + "/.local/bin/othala"

    property var data: null
    readonly property bool ready: root.data !== null

    // Entries are resolved themes, in the same shape as theme.json minus
    // applied_at, so any one of them can be handed straight to Theme.preview.
    readonly property var themes: root.ready ? (root.data.themes || []) : []
    // Saved looks, resolved the same way, each with its name as `preset`.
    readonly property var presets: root.ready ? (root.data.presets || []) : []
    readonly property var schemes: root.ready ? (root.data.schemes || []) : []
    readonly property var wallpapers: root.ready ? (root.data.wallpapers || []) : []

    // Themes and presets the CLI could not resolve, each with the reason. Shown rather
    // than hidden: a theme that quietly vanished from the switcher tells
    // nobody that its wallpaper is missing.
    readonly property var broken: root.ready ? (root.data.broken || []) : []

    // The [overrides] sections of local.toml, which is what `>tweak`
    // edits and the only part of that file othala writes.
    readonly property var overrides: root.ready ? (root.data.overrides || {}) : ({})

    // One request at a time. A click that lands mid-apply replaces whatever
    // was queued instead of interrupting the run: an apply is half a dozen
    // emitters and a reload hook each, and killing it halfway leaves the
    // fragments disagreeing with theme.json. A request is a list of
    // commands; `rest` is what remains of the running one, dropped when a
    // command fails.
    property var queued: null
    property var rest: []
    readonly property bool busy: proc.running || root.queued !== null

    // The last failure, cleared by the next success, shown by the switcher.
    property string error: ""

    property bool rebuilt: false

    function themeFor(id: string): var {
        for (let i = 0; i < root.themes.length; i++) {
            if (root.themes[i].theme === id)
                return root.themes[i];
        }
        return null;
    }

    function wallpaperFor(id: string): var {
        for (let i = 0; i < root.wallpapers.length; i++) {
            if (root.wallpapers[i].id === id)
                return root.wallpapers[i];
        }
        return null;
    }

    // An override by dotted key, as `othala theme set` names them, or
    // undefined when that key is not overridden.
    function tweak(key: string): var {
        const parts = key.split(".");
        let node = root.overrides;
        for (let i = 0; i < parts.length; i++) {
            if (node === null || typeof node !== "object" || !(parts[i] in node))
                return undefined;
            node = node[parts[i]];
        }
        return node;
    }

    function use(id: string): void {
        root.request(["theme", "use", id]);
    }

    // `screen`, a monitor name, sets it on that monitor alone under split.
    function setWallpaper(path: string, screen: string): void {
        root.request(["theme", "wallpaper", path].concat(screen ? ["--screen", screen] : []));
    }

    function set(key: string, value: var): void {
        root.request(["theme", "set", key, String(value)]);
    }

    function unset(key: string): void {
        root.request(["theme", "unset", key]);
    }

    // `>tweak`'s draft: the unsets first, then every set in one run.
    function apply(sets: var, unsets: var): void {
        const steps = [];
        if (unsets.length > 0)
            steps.push(["theme", "unset"].concat(unsets));
        if (sets.length > 0)
            steps.push(["theme", "set"].concat(sets));
        if (steps.length > 0)
            root.run(steps);
    }

    function usePreset(name: string): void {
        root.request(["preset", "use", name]);
    }

    function savePreset(name: string): void {
        root.request(["preset", "save", name]);
    }

    function removePreset(name: string): void {
        root.request(["preset", "rm", name]);
    }

    function refresh(): void {
        root.request(["theme", "index"]);
    }

    function request(args: var): void {
        root.run([args]);
    }

    function run(steps: var): void {
        if (proc.running) {
            root.queued = steps;
            return;
        }
        root.queued = null;
        root.start(steps);
    }

    function start(steps: var): void {
        root.rest = steps.slice(1);
        proc.exec([root.bin].concat(steps[0]));
    }

    // The CLI logs to stderr with info:/warn:/error: prefixes; the last
    // error: line is the one that stopped it.
    function reason(text: string): string {
        const lines = text.trim().split("\n");
        for (let i = lines.length - 1; i >= 0; i--) {
            if (lines[i].startsWith("error: "))
                return lines[i].slice(7);
        }
        return "";
    }

    Process {
        id: proc

        stderr: StdioCollector {
            id: errors
        }

        // Process ends both streams before it reports the exit, so this text
        // is complete by the time onExited runs.
        onExited: (code, status) => {
            if (code === 0) {
                root.error = "";
            } else {
                root.error = root.reason(errors.text) || ("othala exited " + code);
                console.warn("astral: " + proc.command.join(" ") + ": " + root.error);
            }

            if (code === 0 && root.rest.length > 0) {
                root.start(root.rest);
                return;
            }
            const next = root.queued;
            root.queued = null;
            if (next !== null)
                root.start(next);
        }
    }

    // Hyprland follows a preview too. The CLI renders the previewed state's
    // hypr-theme.lua without writing it, and `hyprctl eval` runs it, which
    // sets gaps, borders, rounding and opacity with no reload. Dropping the
    // preview evaluates the applied fragment again. One run at a time: a
    // change mid-run pushes whatever the preview is once it ends.
    property bool hyprStale: false

    Connections {
        target: Theme

        function onPreviewChanged(): void {
            root.previewHyprland();
        }
    }

    function previewHyprland(): void {
        if (!Hyprland.usingLua)
            return;
        if (hypr.running) {
            root.hyprStale = true;
            return;
        }
        root.hyprStale = false;
        // Wrapped in do … end, because hyprctl takes the fragment's leading
        // `--` comment for a flag.
        if (Theme.preview === null)
            hypr.exec(["sh", "-c", "hyprctl eval \"do\n$(cat \"$1\")\nend\"", "sh", root.stateDir + "/generated/hypr-theme.lua"]);
        else
            hypr.exec(["sh", "-c", "lua=$(printf %s \"$1\" | \"$2\" emit hypr --stdout --stdin) && hyprctl eval \"do\n$lua\nend\"", "sh", JSON.stringify(Theme.preview), root.bin]);
    }

    Process {
        id: hypr

        onExited: {
            if (root.hyprStale)
                root.previewHyprland();
        }
    }

    FileView {
        id: file

        path: root.catalogPath
        watchChanges: true
        printErrors: false

        onFileChanged: this.reload()

        onLoaded: {
            try {
                root.data = JSON.parse(this.text());
            } catch (e) {
                console.warn("astral: " + root.catalogPath + " is not valid JSON: " + e);
                root.data = null;
            }
        }

        onLoadFailed: {
            root.data = null;
            // The catalogue is derived data, so a missing one is a thing to
            // build, not an error. Once: if othala cannot write it, showing
            // the switcher empty beats spawning it on every reload.
            if (!root.rebuilt) {
                root.rebuilt = true;
                root.request(["theme", "index"]);
            }
        }
    }
}
