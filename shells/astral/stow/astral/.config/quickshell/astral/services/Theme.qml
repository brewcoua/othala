pragma Singleton

// The resolved theme, as the shell sees it.
//
// ~/.local/state/othala/theme.json is written by `othala theme use` and is the
// only thing this shell reads for appearance (SPECS.md §4.3). A FileView
// watches it, so applying a theme repaints astral with no restart and no
// reload: every colour, radius, font and gap below is a binding.
//
// `c` is the colour map, keyed by the role vocabulary in SPECS.md §3.2.
//
// Until a theme is applied there is nothing to fall back to, so the shell
// draws itself in greys built from Qt.rgba and the bar says so. That is
// deliberately ugly: the fix is `othala theme use <name>`, and a shell that
// quietly looked fine would hide the fact that the theme engine never ran.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    readonly property string statePath: {
        const state = Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state");
        return state + "/othala/theme.json";
    }

    // The committed state, as written by `othala theme use`.
    property var data: null

    // What the switcher (the launcher's `>theme` and `>scheme`) has
    // selected, if anything. Assigning a catalogue entry here repaints the
    // entire shell in that theme without applying it, and clearing it snaps
    // back to the committed state — which is all `Esc` in the switcher does
    // (SPECS.md §4.2). The launcher is the only writer, and it
    // is never persisted: a preview that outlived the shell would be a theme
    // nobody could find in a file.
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

    // Fonts. The shell draws all its text in the theme's monospace family.
    // The fallback is a generic family, not a choice of typeface: naming a
    // real font here would be the tracked-config rule breaking.
    readonly property string fontMono: ready ? root.d.fonts.mono : "monospace"
    readonly property int fontSize: ready ? root.d.fonts.size : 12

    // Layout. The bar is always the left edge, so `layout.bar` is for other
    // backends only.
    readonly property string density: ready ? root.d.layout.density : "comfortable"
    readonly property bool compact: root.density === "compact"
    readonly property var barModules: ready ? root.d.layout.bar_modules : ["workspaces", "clock"]

    // Derived spacing. Everything in the shell measures itself against these,
    // so density and font size move the whole layout together.
    readonly property int pad: root.compact ? 4 : 8
    readonly property int barSize: Math.round(root.fontSize * (root.compact ? 2.1 : 2.6)) + 2 * root.pad
    readonly property int iconSize: Math.round(root.fontSize * (root.compact ? 1.35 : 1.65))

    // Which monitors show the bar: "all", or "primary" for the one set with
    // `othala display primary`, else the one at 0,0, else the first: the
    // monitor the CLI calls primary.
    readonly property string barScreens: ready ? (root.d.layout.bar_screens ?? "all") : "all"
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
        return root.barScreens !== "primary" || screen === root.primaryScreen;
    }

    // The frame around the screen (modules/drawers): this thick on every
    // side but the left, where it is the bar on a monitor that has one.
    readonly property int frame: Math.max(2, root.gap)

    function edge(side: string, screen: var): int {
        return side === "left" && root.hasBar(screen) ? root.barSize : root.frame;
    }

    // Scales for the redesigned surfaces. The steps keep caelestia's
    // proportions but are measured from the theme: `radius` is the largest
    // rounding, density scales spacing and padding, and `fonts.size` is the
    // body size the others step away from.
    readonly property real unit: root.compact ? 0.75 : 1
    readonly property var rounding: ({
            "small": Math.round(root.radius * 0.5),
            "normal": Math.round(root.radius * 0.7),
            "large": root.radius,
            "full": 1000
        })
    readonly property var spacing: ({
            "small": Math.round(7 * root.unit),
            "smaller": Math.round(10 * root.unit),
            "normal": Math.round(12 * root.unit),
            "larger": Math.round(15 * root.unit),
            "large": Math.round(20 * root.unit)
        })
    readonly property var padding: ({
            "small": Math.round(5 * root.unit),
            "smaller": Math.round(7 * root.unit),
            "normal": Math.round(10 * root.unit),
            "larger": Math.round(12 * root.unit),
            "large": Math.round(15 * root.unit)
        })
    // Every icon is one of these sizes, never a multiple picked on the spot,
    // so icons side by side match. `ink` is how much of that box a Material
    // Symbol actually draws: they sit in a 24-unit square with 2 units of
    // margin all round. A picture or a text-font mark (Mark.qml) is sized to
    // the ink, not the box, to look the same size as the symbols beside it.
    readonly property var iconSizes: ({
            "small": Math.round(root.iconSize * 0.75),
            "normal": root.iconSize,
            "larger": Math.round(root.iconSize * 1.5),
            "large": root.iconSize * 2,
            "extraLarge": root.iconSize * 3
        })

    function ink(size: real): int {
        return Math.round(size * 20 / 24);
    }

    readonly property var fontSizes: ({
            "small": root.fontSize - 2,
            "smaller": root.fontSize - 1,
            "normal": root.fontSize,
            "larger": root.fontSize + 2,
            "large": root.fontSize + 5,
            "extraLarge": Math.round(root.fontSize * 2.15)
        })

    // Material 3 motion: durations in ms and cubic bezier control points, for
    // easing.bezierCurve (components/Anim.qml, components/CAnim.qml).
    readonly property var anim: ({
            "durations": {
                "small": 200,
                "normal": 400,
                "large": 600,
                "extraLarge": 1000,
                "expressiveFast": 350,
                "expressiveDefault": 500,
                "expressiveSlow": 650
            },
            "curves": {
                "emphasized": [0.05, 0, 2 / 15, 0.06, 1 / 6, 0.4, 5 / 24, 0.82, 0.25, 1, 1, 1],
                "emphasizedAccel": [0.3, 0, 0.8, 0.15, 1, 1],
                "emphasizedDecel": [0.05, 0.7, 0.1, 1, 1, 1],
                "standard": [0.2, 0, 0, 1, 1, 1],
                "standardAccel": [0.3, 0, 1, 1, 1, 1],
                "standardDecel": [0, 0, 0, 1, 1, 1],
                "expressiveFastSpatial": [0.42, 1.67, 0.21, 0.9, 1, 1],
                "expressiveDefaultSpatial": [0.38, 1.21, 0.22, 1, 1, 1],
                "expressiveSlowSpatial": [0.39, 1.29, 0.35, 0.98, 1, 1],
                "expressiveEffects": [0.34, 0.8, 0.34, 1, 1, 1]
            }
        })

    // The icon font belongs to the shell, not to the theme: icons are named by
    // Material Symbols ligature (components/Icons.qml), so no other family
    // could draw them. Packaged with the shell in packages/shell-astral.json.
    readonly property string iconFont: "Material Symbols Rounded"

    // Radius for something nested inside a surface that already has one.
    function innerRadius(): int {
        return Math.max(0, root.radius - root.pad / 2);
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
                console.warn("astral: " + root.statePath + " is not valid JSON: " + e);
                root.data = null;
            }
        }

        onLoadFailed: {
            console.warn("astral: no theme applied yet (" + root.statePath + " unreadable); run `othala theme use <name>`");
            root.data = null;
        }
    }
}
