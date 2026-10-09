// The displays settings, a modal centred on the focused monitor
// (modules/drawers/Drawers.qml).
//
// Edits collect in `pending`, one config per output in the shape
// Monitors.applyAll takes, and reach Hyprland on Apply, which puts the old
// layout back unless kept within the countdown. The primary, workspace
// bindings and screen-off act at once: none of them can blank a screen.
// "Save" keeps what Hyprland runs across reloads (`othala display save`);
// "nwg-displays" is the fallback for anything not here.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.components

FocusScope {
    id: root

    property bool shown: false
    // Set by the host: the panel scrolls its right column to fit.
    property real maxHeight: 0

    // Output name -> config, starting as what runs.
    property var pending: ({})
    property bool dirty: false
    property string selected: ""
    // Output name -> ICC profile path: Hyprland does not report it back, so
    // it is kept here, for Apply and Save, as long as the shell runs.
    property var icc: ({})
    property bool advanced: false

    readonly property var sel: root.pending[root.selected] ?? null
    readonly property var selInfo: Monitors.list.find(m => m.name === root.selected) ?? null
    readonly property string host: Hypr.focusedMonitor?.name ?? ""

    implicitWidth: Math.round(Theme.fontSize * 66)
    implicitHeight: column.implicitHeight + 2 * Style.padding.large

    Keys.onEscapePressed: Ui.closeAll()

    onShownChanged: {
        Monitors.selected = root.shown ? root.selected : "";
        if (!root.shown)
            return;
        root.advanced = false;
        Monitors.refresh();
        root.reset();
    }

    onSelectedChanged: {
        if (root.shown)
            Monitors.selected = root.selected;
    }

    Connections {
        target: Monitors

        function onListChanged(): void {
            if (!root.dirty)
                root.reset();
        }
    }

    function reset(): void {
        const p = {};
        for (const m of Monitors.list)
            p[m.name] = Object.assign(Monitors.cfgOf(m), {
                "icc": root.icc[m.name] ?? ""
            });
        root.pending = p;
        root.dirty = false;
        if (!(root.selected in p))
            root.selected = root.host in p ? root.host : (Monitors.list[0]?.name ?? "");
    }

    function edit(name: string, changes: var): void {
        const p = Object.assign({}, root.pending);
        p[name] = Object.assign({}, p[name], changes);
        root.pending = p;
        root.dirty = true;
    }

    // "1920x1080@60.00" -> { w, h, r }; "preferred" is the first listed.
    function parse(mode: string, info: var): var {
        const m = /^(\d+)x(\d+)@([\d.]+)/.exec(mode === "preferred" ? (info?.availableModes?.[0] ?? "") : mode);
        return m ? {
            "w": +m[1],
            "h": +m[2],
            "r": +m[3]
        } : {
            "w": 1920,
            "h": 1080,
            "r": 60
        };
    }

    function modesOf(info: var): var {
        return (info?.availableModes ?? []).map(s => root.parse(s, info));
    }

    // Unique resolutions, largest first.
    function resolutions(info: var): var {
        const seen = [];
        for (const m of root.modesOf(info).sort((a, b) => b.w * b.h - a.w * a.h || b.w - a.w)) {
            const key = m.w + "x" + m.h;
            if (!seen.includes(key))
                seen.push(key);
        }
        return seen;
    }

    // Rates at one resolution, highest first; within 0.1 Hz is one rate,
    // as the list repeats modes that differ only in timings.
    function rates(info: var, res: string): var {
        const out = [];
        for (const m of root.modesOf(info).filter(m => m.w + "x" + m.h === res).sort((a, b) => b.r - a.r)) {
            if (!out.some(r => Math.abs(r - m.r) < 0.1))
                out.push(m.r);
        }
        return out;
    }

    // Scales giving a whole-pixel layout size, in Wayland's 1/120 steps:
    // Hyprland nudges any other to the nearest such one.
    function scales(w: int, h: int): var {
        const out = [];
        for (let k = 60; k <= 360; k++) {
            if ((w * 120) % k === 0 && (h * 120) % k === 0)
                out.push(k / 120);
        }
        return out;
    }

    // Layout size, in the units positions are in.
    function logical(c: var): var {
        const m = root.parse(c.mode, Monitors.list.find(i => i.name === c.name));
        const sideways = c.transform % 2 === 1;
        return {
            "w": Math.round((sideways ? m.h : m.w) / c.scale),
            "h": Math.round((sideways ? m.w : m.h) / c.scale)
        };
    }

    function rect(c: var): var {
        const s = root.logical(c);
        return Qt.rect(c.x, c.y, s.w, s.h);
    }

    // Outputs drawn on the canvas: on and not mirroring, so with a place.
    readonly property var placed: Object.values(root.pending).filter(c => !c.disabled && c.mirror === "")

    // Where a dragged output lands. It always ends up against another one,
    // on the side that moves it least without overlapping a third: a gap
    // between monitors is one the cursor cannot cross. Along that side it
    // lines up with the other's start, end or centre when within `near`,
    // in layout pixels.
    function settle(name: string, x: real, y: real, near: real): point {
        // Plain objects: an array of Qt.rect values is not a JS array here,
        // and loses flatMap and friends.
        const box = c => {
            const s = root.logical(c);
            return {
                "x": c.x,
                "y": c.y,
                "width": s.w,
                "height": s.h
            };
        };
        const me = box(root.pending[name]);
        const others = [];
        for (const c of root.placed) {
            if (c.name !== name)
                others.push(box(c));
        }
        if (others.length === 0)
            return Qt.point(Math.round(x), Math.round(y));
        // Slides `v` along a side from `lo` of length `len`, sharing at least
        // a tenth of the shorter of the two.
        const along = (v, size, lo, len) => {
            const keep = Math.min(size, len) * 0.1;
            v = Math.max(lo - size + keep, Math.min(lo + len - keep, v));
            for (const t of [lo, lo + len - size, lo + (len - size) / 2]) {
                if (Math.abs(t - v) < near)
                    return t;
            }
            return v;
        };
        const overlaps = (cx, cy) => others.some(o => cx < o.x + o.width && cx + me.width > o.x && cy < o.y + o.height && cy + me.height > o.y);
        const spots = [];
        for (const o of others)
            spots.push([o.x - me.width, along(y, me.height, o.y, o.height)], [o.x + o.width, along(y, me.height, o.y, o.height)], [along(x, me.width, o.x, o.width), o.y - me.height], [along(x, me.width, o.x, o.width), o.y + o.height]);
        const cost = p => Math.hypot(p[0] - x, p[1] - y);
        const free = spots.filter(p => !overlaps(p[0], p[1]));
        const best = (free.length > 0 ? free : spots).reduce((a, b) => cost(b) < cost(a) ? b : a);
        return Qt.point(Math.round(best[0]), Math.round(best[1]));
    }

    function apply(): void {
        root.dirty = false;
        Monitors.applyAll(Object.values(root.pending));
    }

    // Steps `list` from `current` by `delta`, clamped.
    function stepIn(list: var, current: var, delta: int): var {
        const i = list.indexOf(current);
        return list[Math.max(0, Math.min(list.length - 1, (i < 0 ? 0 : i) + delta))];
    }

    ColumnLayout {
        id: column

        anchors.fill: parent
        anchors.margins: Style.padding.large
        spacing: Style.spacing.normal

        RowLayout {
            Layout.fillWidth: true
            spacing: Style.spacing.small

            StyledText {
                Layout.fillWidth: true
                text: "Displays"
                font.pixelSize: Style.fontSizes.large
                font.bold: true
            }

            Chip {
                glyph: Icons.display
                text: "Identify"
                onClicked: Monitors.showIdentify()
            }

            IconButton {
                icon: Icons.close
                onClicked: Ui.closeAll()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            visible: Monitors.nwgLayout
            spacing: Style.spacing.small

            Glyph {
                text: Icons.warning
                color: Theme.c.error
            }

            StyledText {
                Layout.fillWidth: true
                text: "nwg-displays' ~/.config/hypr/monitors.lua loads after this layout and overrides it on every reload."
                wrapMode: Text.Wrap
                color: Theme.c.error
            }

            Chip {
                text: "Remove it"
                onClicked: Monitors.removeNwgLayout()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Style.spacing.large

            // The arrangement, then the workspaces.
            ColumnLayout {
                Layout.fillWidth: true
                Layout.preferredWidth: 3
                Layout.alignment: Qt.AlignTop
                spacing: Style.spacing.normal

                DisplayCanvas {
                    id: canvas

                    panel: root
                }

                // Outputs off or mirroring have no place on the canvas.
                Flow {
                    Layout.fillWidth: true
                    spacing: Style.spacing.small
                    visible: children.length > 1

                    Repeater {
                        model: Object.values(root.pending).filter(c => c.disabled || c.mirror !== "")

                        Chip {
                            required property var modelData

                            text: modelData.name + (modelData.disabled ? " (off)" : " (mirrors " + modelData.mirror + ")")
                            selected: modelData.name === root.selected
                            onClicked: root.selected = modelData.name
                        }
                    }
                }

                SectionHeader {
                    text: "Workspaces"
                }

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Style.spacing.large
                    rowSpacing: 0

                    Repeater {
                        model: 10

                        Stepper {
                            required property int index
                            readonly property string ws: String(index + 1)
                            readonly property string bound: Monitors.rules.find(r => r.workspaceString === ws && (r.monitor ?? "") !== "")?.monitor ?? ""
                            readonly property var choices: [""].concat(Monitors.list.filter(m => !m.disabled).map(m => m.name))

                            label: ws
                            value: bound === "" ? "any" : bound
                            onStep: delta => {
                                const to = root.stepIn(choices, bound, delta);
                                if (to === bound)
                                    return;
                                if (to === "")
                                    Monitors.unbindWorkspace(ws);
                                else
                                    Monitors.bindWorkspace(ws, to);
                            }
                        }
                    }
                }

                StyledText {
                    Layout.fillWidth: true
                    text: "Back to \"any\" saves the layout and reloads Hyprland: a binding cannot be dropped live."
                    font.pixelSize: Style.fontSizes.small
                    color: Theme.c.on_surface_dim
                    wrapMode: Text.Wrap
                }
            }

            // The selected output.
            OutputControls {
                panel: root
                arrangement: canvas
            }
        }

        StyledText {
            Layout.fillWidth: true
            visible: Monitors.error !== ""
            text: Monitors.error
            color: Theme.c.error
            wrapMode: Text.Wrap
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Style.spacing.small

            Chip {
                glyph: Icons.external
                text: "nwg-displays"
                onClicked: {
                    Ui.closeAll();
                    Monitors.advanced();
                }
            }

            StyledText {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                visible: Monitors.confirming
                text: "Keep these settings? Reverting in " + Monitors.countdown + " s"
            }

            Item {
                Layout.fillWidth: true
                visible: !Monitors.confirming
            }

            Chip {
                visible: Monitors.confirming
                glyph: Icons.undo
                text: "Revert"
                onClicked: Monitors.revert()
            }

            Chip {
                visible: Monitors.confirming
                glyph: Icons.check
                text: "Keep"
                selected: true
                onClicked: Monitors.keep()
            }

            Chip {
                visible: !Monitors.confirming
                enabled: root.dirty
                glyph: Icons.undo
                text: "Discard"
                onClicked: root.reset()
            }

            Chip {
                visible: !Monitors.confirming
                glyph: Icons.save
                text: "Save"
                onClicked: Monitors.save(root.icc)
            }

            Chip {
                visible: !Monitors.confirming
                enabled: root.dirty
                glyph: Icons.check
                text: "Apply"
                selected: true
                onClicked: root.apply()
            }
        }
    }
}
