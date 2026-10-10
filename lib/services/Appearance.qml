pragma Singleton

// The look catalogue (presets, schemes, wallpapers), and what the shell asks
// of the CLI about looks.
//
// SPECS.md §4.3 keeps theme resolution out of the shell: matugen, scheme
// merging and override precedence live in the othala binary and nowhere
// else. The switcher still has to show what every theme would look like before
// it is applied, so the CLI writes the answer down — ~/.local/state/othala/themes.json,
// one fully resolved entry per preset, rebuilt by `othala theme index` and by
// every apply. Reading it here makes a preview a binding rather than a
// subprocess, over a file watched exactly the way Theme.qml watches theme.json.
//
// Applying is the other half. `othala preset use` writes theme.json, renders the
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

    // Entries are resolved presets, in the same shape as theme.json minus
    // applied_at, so any one of them can be handed straight to Theme.preview.
    // `shipped` marks the repository's; a user preset's `preset` is its own
    // name, a shipped one's is itself.
    readonly property var presets: root.ready ? (root.data.presets || []) : []
    readonly property var schemes: root.ready ? (root.data.schemes || []) : []
    readonly property var wallpapers: root.ready ? (root.data.wallpapers || []) : []

    // Presets the CLI could not resolve, each `{preset, error}`. Shown rather
    // than hidden: a preset that quietly vanished from the switcher tells
    // nobody that its wallpaper is missing.
    readonly property var broken: root.ready ? (root.data.broken || []) : []

    // The [overrides] sections of local.toml, the only part of that file
    // othala writes.
    readonly property var overrides: root.ready ? (root.data.overrides || {}) : ({})

    // The preset whose look is applied, the one `othala preset list` stars.
    // A user preset applies as its base, so theme.json names the base; the
    // user preset is the one whose catalogue entry, resolved as if applied,
    // matches theme.json in all but names and stamps. Else the shipped one
    // theme.json names.
    readonly property string active: {
        const now = Theme.data;
        if (!now)
            return "";
        const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
        const own = root.presets.find(p => !p.shipped && p.wallpaper?.path === now.wallpaper?.path && ["scheme", "variant", "match_wallpaper", "colors", "shape", "fonts"].every(k => same(p[k], now[k])));
        return own?.preset ?? now.preset;
    }

    property bool rebuilt: false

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

    // `screen`, a monitor name, sets it on that monitor alone under split.
    function setWallpaper(path: string, screen: string): void {
        Othala.request(["theme", "wallpaper", path].concat(screen ? ["--screen", screen] : []));
    }

    // Back to the base preset's own wallpaper, keeping the overrides.
    function ownWallpaper(): void {
        Othala.request(["theme", "wallpaper", "--own"]);
    }

    // `done(error)` as Othala.request gives it.
    function set(key: string, value: var, done: var): void {
        Othala.request(["theme", "set", key, String(value)], done);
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

    // How far a wallpaper sits from the applied scheme, 0 to 1. Mostly hue:
    // each colourful swatch's distance round the wheel to the primary or
    // secondary colour (the tertiary is a counterpoint, and pulls in greens),
    // the biggest swatches counting most, a grey one counting as half a miss
    // so a speck of the right red does not carry a grey picture; one with no
    // colour at all misses entirely. The rest is lightness, the biggest
    // swatch against the ground, so a pale picture loses under a dark scheme.
    // The applied scheme, not the previewed one, so the order holds while
    // browsing.
    function fit(colors: var): real {
        const accents = ["primary", "secondary"].map(r => Qt.color(Theme.data.colors[r]).hslHue * 360);
        const chroma = c => Math.max(c.r, c.g, c.b) - Math.min(c.r, c.g, c.b);
        let miss = 0, weights = 0, colourful = false;
        colors.forEach((hex, i) => {
            const c = Qt.color(hex);
            let d = 0.5;
            if (chroma(c) >= 0.12) {
                colourful = true;
                const hue = c.hslHue * 360;
                d = Math.min(...accents.map(a => Math.min(Math.abs(hue - a), 360 - Math.abs(hue - a)))) / 180;
            }
            miss += d / (i + 1);
            weights += 1 / (i + 1);
        });
        const hue = colourful ? miss / weights : 1;
        const light = Math.abs(Qt.color(colors[0]).hslLightness - Qt.color(Theme.data.colors.base).hslLightness);
        return 0.75 * hue + 0.25 * light;
    }

    // Every wallpaper, the closest to the applied scheme first and those
    // without colours last; nothing to rank against without a theme applied.
    readonly property var ranked: {
        if (Theme.data === null)
            return root.wallpapers;
        const score = new Map(root.wallpapers.filter(w => (w.colors ?? []).length > 0).map(w => [w.id, root.fit(w.colors)]));
        return root.wallpapers.slice().sort((a, b) => (score.get(a.id) ?? 2) - (score.get(b.id) ?? 2));
    }

    // The applied theme with `edits` (dotted path to value) written into a
    // copy, for Theme.preview. Faithful for the keys theme.json holds; a
    // theme's own value and matugen's colours are the CLI's to work out.
    function patched(edits: var): var {
        if (Theme.data === null)
            return null;
        const next = JSON.parse(JSON.stringify(Theme.data));
        for (const path in edits)
            Util.set(next, path, edits[path]);
        return next;
    }

    // Copies a scheme and selects the copy, in one request: the queue keeps
    // only the newest, so two requests would lose the first.
    function copyScheme(source: string, name: string): void {
        Othala.run([["scheme", "copy", source, name], ["theme", "set", "scheme", name]]);
    }

    // `value` is `#rrggbb` or a key of the scheme's palette.
    function setSchemeColour(name: string, role: string, value: string): void {
        Othala.request(["scheme", "set", name, role, value]);
    }

    function removeScheme(name: string): void {
        Othala.request(["scheme", "rm", name]);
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
