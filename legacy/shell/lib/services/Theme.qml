pragma Singleton

// The resolved theme, as the shell sees it.
//
// ~/.local/state/othala/theme.json is written by `othala preset use` and is the
// only thing a shell reads for appearance. A FileView watches it, so
// applying a preset repaints the shell with no restart and no reload: every
// colour, radius, font and gap below is a binding. What a shell derives from
// them (scales, spacing, motion) is its own.
//
// `c` is the colour map, keyed by the role vocabulary in SPECS.md §3.2.
//
// Until a theme is applied there is nothing to fall back to, so the shell
// draws itself in greys built from Qt.rgba and the bar says so. That is
// deliberately ugly: the fix is `othala preset use <name>`, and a shell that
// quietly looked fine would hide the fact that the theme engine never ran.

import QtQuick
import Quickshell
import Quickshell.Io
import qs.lib

Singleton {
    id: root

    readonly property string statePath: Othala.stateDir + "/theme.json"

    // The theme.json format this reads (`schema` in the file).
    readonly property int schema: 2
    property bool schemaWarned: false

    // The committed state, as written by `othala preset use`.
    property var data: null

    // What a settings control is previewing, if anything. Assigning a
    // resolved state here repaints the entire shell in it without applying
    // it, and clearing it snaps back to the committed state (SPECS.md §4.2).
    // It is never persisted: a preview that outlived the shell would be a
    // look nobody could find in a file.
    property var preview: null

    readonly property var d: root.preview !== null ? root.preview : root.data
    readonly property bool ready: root.d !== null

    readonly property string themeName: ready ? root.d.name : "no theme"
    readonly property string variant: ready ? root.d.variant : "dark"
    readonly property bool dark: variant !== "light"
    readonly property string wallpaper: (ready && root.d.wallpaper) ? (root.d.wallpaper.path || "") : ""

    // What a state shows on one monitor: its own picture under split, its
    // piece under stretch, else the wallpaper (SPECS.md §5.1).
    function wallpaperOn(state: var, screen: string): string {
        const w = state?.wallpaper;
        if (!w)
            return "";
        return (w.screens ?? {})[screen] ?? w.path ?? "";
    }

    // Colours, by role.
    readonly property var c: ready ? root.d.colors : root.greys()

    // Shape. `alpha` rather than `opacity` because this is not an Item and the
    // name would read like one.
    readonly property int radius: ready ? root.d.shape.radius : 0
    readonly property int gap: ready ? root.d.shape.gap : 6
    readonly property int border: ready ? root.d.shape.border : 1
    readonly property bool blur: ready ? root.d.shape.blur : false
    readonly property real alpha: ready ? root.d.shape.opacity : 1

    // Fonts. The fallback is a generic family, not a choice of typeface: naming a
    // real font here would be the tracked-config rule breaking.
    readonly property string fontUi: ready ? root.d.fonts.ui : "sans-serif"
    readonly property string fontMono: ready ? root.d.fonts.mono : "monospace"
    readonly property int fontSize: ready ? root.d.fonts.size : 12

    // Layout is the shell's own (Settings), not the theme's.
    readonly property string density: Settings.density
    readonly property bool compact: root.density === "compact"
    readonly property var barModules: ready ? Settings.bar.modules.filter(m => !Settings.bar.hidden.includes(m)) : ["workspaces", "clock"]
    readonly property var miniModules: ready ? Settings.bar.mini.filter(m => !Settings.bar.hidden.includes(m)) : []

    // Which monitors show the full bar: "all", or under "primary" and
    // "split" the one set with `othala display primary`, else the one at
    // 0,0, else the first: the monitor the CLI calls primary.
    readonly property var primaryScreen: {
        const screens = Quickshell.screens;
        for (let i = 0; i < screens.length; i++) {
            if (screens[i].name === Monitors.primary)
                return screens[i];
        }
        for (let i = 0; i < screens.length; i++) {
            if (screens[i].x === 0 && screens[i].y === 0)
                return screens[i];
        }
        return screens.length > 0 ? screens[0] : null;
    }

    function hasBar(screen: var): bool {
        return Settings.bar.screens === "all" || screen === root.primaryScreen;
    }

    // Under "split", the edge of a screen other than the primary that gets
    // the short bar: the one facing the primary, across the bar's own axis,
    // so the short bar runs parallel to the full one. "" elsewhere.
    function miniEdge(screen: var): string {
        const p = root.primaryScreen;
        if (Settings.bar.screens !== "split" || !screen || !p || screen === p)
            return "";
        if (Settings.bar.edge === "left" || Settings.bar.edge === "right")
            return screen.x + screen.width / 2 < p.x + p.width / 2 ? "right" : "left";
        return screen.y + screen.height / 2 < p.y + p.height / 2 ? "bottom" : "top";
    }

    // Emergency palette: readable, obviously wrong, and free of any colour
    // literal. Only used before the first `othala theme use`.
    function greys(): var {
        const g = v => Qt.rgba(v, v, v, 1);
        const o = {
            "base": g(0.07),
            "surface": g(0.11),
            "surface_alt": g(0.16),
            "overlay": g(0.24),
            "on_surface": g(0.88),
            "on_surface_dim": g(0.55),
            "primary": g(0.78),
            "on_primary": g(0.07),
            "secondary": g(0.66),
            "on_secondary": g(0.07),
            "tertiary": g(0.60),
            "accent": g(0.84),
            "success": g(0.72),
            "warning": g(0.72),
            "error": g(0.72),
            "on_error": g(0.07),
            "border": g(0.26),
            "border_active": g(0.52)
        };
        for (let i = 0; i < 16; i++) {
            o["ansi" + i] = g(i < 8 ? 0.08 + i * 0.09 : 0.46 + (i - 8) * 0.07);
        }
        return o;
    }

    // Material 3 surface containers, without new scheme roles: the surface
    // tinted towards its own text colour, one step per level (0 to 4).
    function layer(level: int): color {
        const k = [0, 0.04, 0.08, 0.11, 0.14][Math.max(0, Math.min(4, level))];
        return Qt.tint(root.c.surface, root.fade(root.c.on_surface, k));
    }

    // A role colour with an alpha channel, for scrims and hover states.
    function fade(colour: color, a: real): color {
        return Qt.rgba(colour.r, colour.g, colour.b, a);
    }

    FileView {
        id: file

        path: root.statePath
        watchChanges: true
        printErrors: false

        onFileChanged: this.reload()

        onLoaded: {
            try {
                root.data = JSON.parse(this.text());
            } catch (e) {
                console.warn("othala: " + root.statePath + " is not valid JSON: " + e);
                root.data = null;
                return;
            }
            if (root.data.schema !== root.schema && !root.schemaWarned) {
                root.schemaWarned = true;
                console.warn("othala: " + root.statePath + " has schema " + root.data.schema + ", this shell reads " + root.schema);
            }
        }

        onLoadFailed: {
            console.warn("othala: no theme applied yet (" + root.statePath + " unreadable); run `othala preset use <name>`");
            root.data = null;
        }
    }
}
