pragma Singleton

// The resolved look, as the shell sees it.
//
// ~/.local/state/othala/look.json is written by `othala look use` and is the
// only thing this shell reads for appearance (SPECS.md §4.3). A FileView
// watches it, so applying a look repaints astral with no restart and no
// reload: every colour, radius, font and gap below is a binding.
//
// `c` is the colour map, keyed by the role vocabulary in SPECS.md §3.2.
//
// Until a look is applied there is nothing to fall back to, so the shell
// draws itself in greys built from Qt.rgba and the bar says so. That is
// deliberately ugly: the fix is `othala look use <name>`, and a shell that
// quietly looked fine would hide the fact that the look engine never ran.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    readonly property string statePath: {
        const state = Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state");
        return state + "/othala/look.json";
    }

    // The committed state, as written by `othala look use`.
    property var data: null

    // What the switcher is hovering over, if anything. Assigning a catalogue
    // entry here repaints the entire shell in that look without applying it,
    // and clearing it snaps back to the committed state — which is all `Esc`
    // in the switcher does (SPECS.md §4.2). Nothing else writes this, and it
    // is never persisted: a preview that outlived the shell would be a look
    // nobody could find in a file.
    property var preview: null

    readonly property var d: root.preview !== null ? root.preview : root.data
    readonly property bool ready: root.d !== null

    readonly property string lookName: ready ? root.d.name : "no look"
    readonly property string variant: ready ? root.d.variant : "dark"
    readonly property bool dark: variant !== "light"
    readonly property string wallpaper: (ready && root.d.wallpaper) ? (root.d.wallpaper.path || "") : ""

    // Colours, by role.
    readonly property var c: ready ? root.d.colors : root.greys()

    // Shape. `alpha` rather than `opacity` because this is not an Item and the
    // name would read like one.
    readonly property int radius: ready ? root.d.shape.radius : 0
    readonly property int gap: ready ? root.d.shape.gap : 6
    readonly property int border: ready ? root.d.shape.border : 1
    readonly property bool blur: ready ? root.d.shape.blur : false
    readonly property real alpha: ready ? root.d.shape.opacity : 1

    // Fonts. The fallbacks are generic families, not a choice of typeface:
    // naming a real font here would be the tracked-config rule breaking.
    readonly property string fontUi: ready ? root.d.fonts.ui : "sans-serif"
    readonly property string fontMono: ready ? root.d.fonts.mono : "monospace"
    readonly property int fontSize: ready ? root.d.fonts.size : 12

    // Layout.
    readonly property string barEdge: ready ? root.d.layout.bar : "top"

    // A vertical bar is a different layout, not a rotated one: the window
    // title and the media label have nowhere to go. Until astral has that
    // layout, `left` and `right` fall back to the top edge, loudly.
    readonly property bool barSupported: root.barEdge === "top" || root.barEdge === "bottom"
    readonly property string barAnchor: root.barSupported ? root.barEdge : "top"
    readonly property string density: ready ? root.d.layout.density : "comfortable"
    readonly property bool compact: root.density === "compact"
    readonly property var barModules: ready ? root.d.layout.bar_modules : ["workspaces", "clock"]

    // Derived spacing. Everything in the shell measures itself against these,
    // so density and font size move the whole layout together.
    readonly property int pad: root.compact ? 4 : 8
    readonly property int barSize: Math.round(root.fontSize * (root.compact ? 2.1 : 2.6)) + 2 * root.pad
    readonly property int iconSize: Math.round(root.fontSize * 1.25)

    // Radius for something nested inside a surface that already has one.
    function innerRadius(): int {
        return Math.max(0, root.radius - root.pad / 2);
    }

    // Emergency palette: readable, obviously wrong, and free of any colour
    // literal. Only used before the first `othala look use`.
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
            console.warn("astral: no look applied yet (" + root.statePath + " unreadable); run `othala look use <name>`");
            root.data = null;
        }
    }
}
