// The layouts, variants and options xkb knows, parsed from the rules file's
// `! layout`, `! variant` and `! option` sections. Read when the page that
// holds this is created.
//
//   layouts: [{ code, name }]
//   variants: [{ code, layout, name }]  (name without the "us: " prefix)
//   options: { "caps:escape": "Make Caps Lock an additional Esc" }

import QtQuick
import Quickshell.Io

Item {
    id: root

    property var layouts: []
    property var variants: []
    property var options: ({})

    function name(layout: string): string {
        return root.layouts.find(l => l.code === layout)?.name ?? layout;
    }

    function variantsOf(layout: string): var {
        return root.variants.filter(v => v.layout === layout);
    }

    FileView {
        path: "/usr/share/X11/xkb/rules/evdev.lst"
        printErrors: false
        onLoaded: {
            const layouts = [];
            const variants = [];
            const options = {};
            let section = "";
            for (const line of this.text().split("\n")) {
                if (line.startsWith("!")) {
                    section = line.slice(1).trim();
                    continue;
                }
                const m = line.match(/^\s+(\S+)\s+(.*)$/);
                if (!m)
                    continue;
                if (section === "layout") {
                    layouts.push({
                        "code": m[1],
                        "name": m[2]
                    });
                } else if (section === "variant") {
                    // "us: English (Dvorak)": the layout it belongs to, then its name.
                    const v = m[2].match(/^(\S+): (.*)$/);
                    if (v) {
                        variants.push({
                            "code": m[1],
                            "layout": v[1],
                            "name": v[2]
                        });
                    }
                } else if (section === "option") {
                    options[m[1]] = m[2];
                }
            }
            root.layouts = layouts;
            root.variants = variants;
            root.options = options;
        }
    }
}
