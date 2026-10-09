pragma Singleton

// The theme catalogue, and what the shell asks of the CLI about themes.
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
import qs.lib

Singleton {
    id: root

    readonly property string catalogPath: Othala.stateDir + "/themes.json"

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
        return Util.get(root.overrides, key);
    }

    function use(id: string): void {
        Othala.request(["theme", "use", id]);
    }

    // `screen`, a monitor name, sets it on that monitor alone under split.
    function setWallpaper(path: string, screen: string): void {
        Othala.request(["theme", "wallpaper", path].concat(screen ? ["--screen", screen] : []));
    }

    function set(key: string, value: var): void {
        Othala.request(["theme", "set", key, String(value)]);
    }

    function unset(key: string): void {
        Othala.request(["theme", "unset", key]);
    }

    // `>tweak`'s draft: the unsets first, then every set in one run.
    function apply(sets: var, unsets: var): void {
        const steps = [];
        if (unsets.length > 0)
            steps.push(["theme", "unset"].concat(unsets));
        if (sets.length > 0)
            steps.push(["theme", "set"].concat(sets));
        if (steps.length > 0)
            Othala.run(steps);
    }

    function usePreset(name: string): void {
        Othala.request(["preset", "use", name]);
    }

    function savePreset(name: string): void {
        Othala.request(["preset", "save", name]);
    }

    function removePreset(name: string): void {
        Othala.request(["preset", "rm", name]);
    }

    function refresh(): void {
        Othala.request(["theme", "index"]);
    }

    // Hyprland follows a preview too. The CLI renders the previewed state's
    // hypr-theme.lua without writing it, and `hyprctl eval` runs it, which
    // sets gaps, borders, rounding and opacity with no reload. Dropping the
    // preview evaluates the applied fragment again. One run at a time: a
    // change mid-run pushes whatever the preview is once it ends.
    //
    // Not Othala's queue, on purpose: that queue runs `othala` alone (these
    // runs need a shell pipe and hyprctl), and its newest-replaces-queued rule
    // would let a preview cancel a queued apply, or an apply drop a preview
    // that must still be undone. A preview also is not an apply: it writes no
    // fragment, so it neither sets Othala.error nor makes Othala.busy true.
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
            hypr.exec(["sh", "-c", "hyprctl eval \"do\n$(cat \"$1\")\nend\"", "sh", Othala.stateDir + "/generated/hypr-theme.lua"]);
        else
            hypr.exec(["sh", "-c", "lua=$(printf %s \"$1\" | \"$2\" emit hypr --stdout --stdin) && hyprctl eval \"do\n$lua\nend\"", "sh", JSON.stringify(Theme.preview), Othala.bin]);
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
                console.warn("othala: " + root.catalogPath + " is not valid JSON: " + e);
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
                Othala.request(["theme", "index"]);
            }
        }
    }
}
