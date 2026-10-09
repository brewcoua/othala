// The launcher's `>` commands: the theme switcher, a calculator, and the
// session actions.
//
// `>` alone lists the commands; `>theme ` and its siblings list what that
// command offers, filtered by the rest of the line. Each row is a plain
// object the launcher draws and runs:
//
//   icon (the name of a glyph in the shell's icon set) or image (a file),
//   title, subtitle,
//   colors (a palette, drawn as swatches), current (marked with a check),
//   run (Enter), complete (Enter fills the field with it instead of running),
//   keep (the launcher stays open after run), preview (a resolved theme for
//   Theme.preview while the row is selected), palette (a wallpaper's main
//   colours, as `#rrggbb`), fits (a wallpaper among the closest to the
//   scheme, badged), remove (Delete).
//
// `>tweak` has no rows: the launcher shows a panel over Tweaks.qml instead.
//
// The shell resolves nothing: rows come from the catalogue in Themes.qml and
// every apply is a run of the CLI.

import QtQuick
import Quickshell
import Quickshell.Io
import qs.lib
import qs.lib.services

Item {
    id: root

    // The launcher's field, `>` included.
    required property string text

    // Every command, defined once. `args`: it takes a line after its name,
    // so the listing completes to `>name ` rather than running it. `view`
    // says how the shell draws its rows: "list", "looks" (tall, for rows
    // with a wallpaper), "strip" (wallpaper pictures) or "panel" (no rows).
    // `rows()` are the rows for the line after the name; a command without
    // `args` has `run` instead, and `keep` leaves the launcher open after it.
    readonly property var registry: [
        {
            "name": "theme",
            "icon": "palette",
            "subtitle": "Switch theme, previewed as you move",
            "args": true,
            "view": "looks",
            "rows": root.themeRows
        },
        {
            "name": "wallpaper",
            "icon": "wallpaper",
            "subtitle": "Change the wallpaper and keep the theme",
            "args": true,
            "view": "strip",
            "rows": root.wallpaperRows
        },
        {
            "name": "scheme",
            "icon": "colours",
            "subtitle": "Pin every theme to one colour scheme",
            "args": true,
            "view": "list",
            "rows": root.schemeRows
        },
        {
            "name": "tweak",
            "icon": "tune",
            "subtitle": "Override radius, gaps, fonts and the rest",
            "args": true,
            "view": "panel"
        },
        {
            "name": "preset",
            "icon": "preset",
            "subtitle": "Save the look under a name, switch back to it, Delete removes",
            "args": true,
            "view": "looks",
            "rows": root.presetRows
        },
        {
            "name": "calc",
            "icon": "calculate",
            "subtitle": "Calculate with qalc, Enter copies the result",
            "args": true,
            "view": "list",
            "rows": root.calcRows
        },
        {
            "name": "index",
            "icon": "refresh",
            "subtitle": "Rebuild the theme catalogue",
            "keep": true,
            "run": () => Themes.refresh()
        },
        {
            "name": "lock",
            "icon": "lock",
            "subtitle": "Lock the screen",
            "run": () => Session.lock()
        },
        {
            "name": "sleep",
            "icon": "suspend",
            "subtitle": "Lock, then suspend",
            "run": () => Session.suspend()
        },
        {
            "name": "logout",
            "icon": "logout",
            "subtitle": "End the Hyprland session",
            "run": () => Session.logout()
        },
        {
            "name": "reboot",
            "icon": "reboot",
            "subtitle": "Restart the machine",
            "run": () => Session.reboot()
        },
        {
            "name": "shutdown",
            "icon": "power",
            "subtitle": "Power off",
            "run": () => Session.poweroff()
        }
    ]

    readonly property string body: root.text.slice(1)
    readonly property int space: root.body.indexOf(" ")
    // The command typed so far, and what follows it. `>tweaks` is `>tweak`.
    readonly property string typed: (root.space < 0 ? root.body : root.body.slice(0, root.space)).toLowerCase()
    readonly property string name: root.typed === "tweaks" ? "tweak" : root.typed
    readonly property string needle: root.space < 0 ? "" : root.body.slice(root.space + 1).trim().toLowerCase()
    readonly property var entry: root.registry.find(c => c.name === root.name) ?? null
    readonly property bool listing: root.space < 0 || root.entry === null || !root.entry.args
    // How the rows of the command being typed are drawn, "" while listing.
    readonly property string view: root.listing ? "" : root.entry.view

    readonly property var results: root.listing ? root.commandRows() : (root.entry.rows ? root.entry.rows() : [])

    function commandRows(): var {
        return root.registry.filter(c => c.name.startsWith(root.name)).map(c => ({
                    "icon": c.icon,
                    "title": ">" + c.name,
                    "subtitle": c.subtitle,
                    "complete": c.args ? ">" + c.name + " " : undefined,
                    "keep": c.keep === true,
                    "run": c.run
                }));
    }

    function themeRows(): var {
        const rows = Themes.themes.filter(t => Util.matches(t.name + " " + t.theme + " " + t.scheme, root.needle)).map(t => ({
                    "image": t.wallpaper ? (t.wallpaper.thumb || t.wallpaper.path || "") : "",
                    "title": t.name,
                    "subtitle": t.match_wallpaper ? t.scheme + " · matches wallpaper" : t.scheme,
                    "colors": t.colors,
                    "current": Theme.data !== null && Theme.data.theme === t.theme,
                    "keep": true,
                    "preview": t,
                    "run": () => Themes.use(t.theme)
                }));
        // Listed, not dropped: a theme that quietly vanished tells nobody
        // its wallpaper is missing. The reason the CLI gave is the fix.
        for (const b of Themes.broken) {
            if (b.theme && Util.matches(b.theme, root.needle))
                rows.push({
                    "icon": "warning",
                    "title": b.theme,
                    "subtitle": b.error,
                    "keep": true,
                    "run": () => {}
                });
        }
        return rows;
    }

    // Saved looks (`othala preset`), previewed like themes. A valid name
    // typed saves the look as it is now under that name.
    function presetRows(): var {
        const rows = [];
        if (/^[a-z0-9][a-z0-9_-]*$/.test(root.needle) && root.needle.length <= 64) {
            const name = root.needle;
            const taken = Themes.presets.some(p => p.preset === name);
            rows.push({
                "icon": "save",
                "title": (taken ? "Replace " : "Save the current look as ") + name,
                "subtitle": "Theme, tweaks and wallpapers, as they are now",
                "keep": true,
                "run": () => Themes.savePreset(name)
            });
        }
        for (const p of Themes.presets) {
            if (Util.matches(p.preset + " " + p.name + " " + p.scheme, root.needle))
                rows.push({
                    "image": p.wallpaper ? (p.wallpaper.thumb || p.wallpaper.path || "") : "",
                    "title": p.preset,
                    "subtitle": p.name + " · " + p.scheme,
                    "colors": p.colors,
                    "keep": true,
                    "preview": p,
                    "run": () => Themes.usePreset(p.preset),
                    "remove": () => Themes.removePreset(p.preset)
                });
        }
        for (const b of Themes.broken) {
            if (b.preset && Util.matches(b.preset, root.needle))
                rows.push({
                    "icon": "warning",
                    "title": b.preset,
                    "subtitle": b.error,
                    "keep": true,
                    "run": () => {},
                    "remove": () => Themes.removePreset(b.preset)
                });
        }
        return rows;
    }

    // The applied theme under another wallpaper. Its colours stay as they
    // are: for a theme that matches its wallpaper, the new ones are
    // matugen's to work out, on apply. Under split only the launcher's
    // screen changes, and the wallpaper itself only if that is the primary.
    function wallpaperPreview(w: var): var {
        if (Theme.data === null)
            return null;
        const now = Theme.data.wallpaper;
        const here = root.screen;
        const split = now.mode === "split" && here !== "";
        const primary = Hypr.focusedMonitor?.name === Theme.primaryScreen?.name;
        const screens = split ? Object.assign({}, now.screens, {
            [here]: w.path
        }) : {};
        return Object.assign({}, Theme.data, {
            "wallpaper": Object.assign({}, now, split && !primary ? {
                "screens": screens
            } : {
                "id": w.id,
                "path": w.path,
                "screens": screens
            })
        });
    }

    // The monitor the launcher is on, which a pick changes under split.
    readonly property string screen: Hypr.focusedMonitor?.name ?? ""

    // A file's name without its extension: a wallpaper's id.
    function stem(path: string): string {
        const name = path.slice(path.lastIndexOf("/") + 1);
        const dot = name.lastIndexOf(".");
        return dot > 0 ? name.slice(0, dot) : name;
    }

    // Wallpapers badged as close to the scheme.
    readonly property int fitting: 6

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
            return Themes.wallpapers;
        const score = new Map(Themes.wallpapers.filter(w => (w.colors ?? []).length > 0).map(w => [w.id, root.fit(w.colors)]));
        return Themes.wallpapers.slice().sort((a, b) => (score.get(a.id) ?? 2) - (score.get(b.id) ?? 2));
    }

    // How the wallpaper covers several monitors is `>tweak`'s.
    function wallpaperRows(): var {
        const current = Theme.data !== null ? Theme.data.wallpaper : null;
        const split = current?.mode === "split" && root.screen !== "";
        // Under split, the launcher's screen's pick is the one marked.
        const shown = split ? root.stem((current.screens ?? {})[root.screen] ?? "") : current?.id;
        // The closest `fitting` are badged.
        const fits = Theme.data === null ? [] : root.ranked.filter(w => (w.colors ?? []).length > 0).slice(0, root.fitting).map(w => w.id);
        const rows = [];
        if (current !== null && current.override && root.needle === "")
            rows.push({
                "icon": "undo",
                "title": "The theme's own",
                "keep": true,
                "preview": Themes.themeFor(Theme.data.theme),
                "run": () => Themes.use(Theme.data.theme)
            });
        // Searched by id, by the source's tags and by the colour names the
        // CLI worked out: `>wallpaper orange sunset`, still closest first.
        for (const w of root.ranked) {
            if (Util.startsWords([w.id].concat(w.tags ?? [], w.color_names ?? []).join(" "), root.needle))
                rows.push({
                    "image": w.thumb || w.path,
                    "title": w.id,
                    "palette": w.colors ?? [],
                    "fits": fits.includes(w.id),
                    "current": current !== null && shown === w.id,
                    "keep": true,
                    "preview": root.wallpaperPreview(w),
                    "run": () => Themes.setWallpaper(w.path, split ? root.screen : "")
                });
        }
        return rows;
    }

    // A preview is a colour swap, not a resolve: what a scheme means for a
    // theme is the engine's decision. The swap is faithful except for a
    // theme that derives its colours from its wallpaper, where matugen has
    // the last word, so that theme gets no preview rather than a wrong one.
    function schemePreview(scheme: var): var {
        if (Theme.data === null || Theme.data.match_wallpaper)
            return null;
        const next = JSON.parse(JSON.stringify(Theme.data));
        next.scheme = scheme.scheme;
        next.variant = scheme.variant;
        next.colors = Object.assign({}, scheme.colors, Themes.overrides.colors || {});
        return next;
    }

    function schemeRows(): var {
        const pinned = Themes.tweak("scheme");
        const rows = [];
        if (pinned !== undefined && root.needle === "")
            rows.push({
                "icon": "undo",
                "title": "Follow the theme",
                "subtitle": "Every theme is pinned to " + pinned,
                "keep": true,
                "run": () => Themes.unset("scheme")
            });
        // Under a theme that matches its wallpaper, matugen redoes every
        // colour but the terminal's on apply, so the rows below neither
        // preview nor show much; this says why, and is the way out.
        if (Theme.data?.match_wallpaper && root.needle === "")
            rows.push({
                "icon": "wallpaper",
                "title": "Colours follow the wallpaper",
                "subtitle": "A scheme sets terminal colours only; Enter to use the scheme instead",
                "keep": true,
                "run": () => Themes.set("match_wallpaper", false)
            });
        for (const s of Themes.schemes) {
            if (Util.matches(s.scheme + " " + s.variant, root.needle))
                rows.push({
                    "icon": "colours",
                    "title": s.scheme,
                    "subtitle": s.variant,
                    "colors": s.colors,
                    "current": pinned === s.scheme,
                    "keep": true,
                    "preview": root.schemePreview(s),
                    "run": () => Themes.set("scheme", s.scheme)
                });
        }
        return rows;
    }

    function calcRows(): var {
        if (root.expression === "")
            return [];
        if (!root.qalc)
            return [
                {
                    "icon": "warning",
                    "title": "qalc is not installed",
                    "subtitle": "It comes with libqalculate",
                    "keep": true,
                    "run": () => {}
                }
            ];
        return [
            {
                "icon": "calculate",
                "title": root.answer !== "" ? root.answer : "…",
                "subtitle": root.answer !== "" ? "Enter copies" : root.expression,
                "run": () => Quickshell.execDetached(["wl-copy", root.answer])
            }
        ];
    }

    // The calculator: one qalc at a time, rerun on exit when the expression
    // moved on meanwhile, so fast typing never stacks processes.
    readonly property string expression: !root.listing && root.name === "calc" ? root.body.slice(root.space + 1).trim() : ""
    property string asked: ""
    property string answer: ""

    onExpressionChanged: root.ask()

    function ask(): void {
        if (calc.running || !root.qalc)
            return;
        root.asked = root.expression;
        if (root.asked === "") {
            root.answer = "";
            return;
        }
        calc.exec(["qalc", "-t", root.asked]);
    }

    // A missing binary fails to start without ever reporting an exit, so
    // ask once up front rather than wait on one forever.
    property bool qalc: false

    Process {
        running: true
        command: ["sh", "-c", "command -v qalc"]
        onExited: code => root.qalc = code === 0
    }

    Process {
        id: calc

        stdout: StdioCollector {
            id: output
        }

        onExited: (code, status) => {
            root.answer = code === 0 ? output.text.trim() : "";
            if (root.expression !== root.asked)
                root.ask();
        }
    }
}
