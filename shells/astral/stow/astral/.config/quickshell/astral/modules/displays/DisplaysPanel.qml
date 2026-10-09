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
import QtQuick.Shapes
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

    // A value between two arrows.
    component Stepper: RowLayout {
        id: stepper

        property string label: ""
        property string value: ""

        signal step(int delta)

        Layout.fillWidth: true
        spacing: Style.spacing.small

        StyledText {
            Layout.fillWidth: true
            text: stepper.label
            color: Theme.c.on_surface_dim
        }

        IconButton {
            icon: Icons.remove
            onClicked: stepper.step(-1)
        }

        StyledText {
            Layout.minimumWidth: Math.round(Theme.fontSize * 8)
            horizontalAlignment: Text.AlignHCenter
            text: stepper.value
        }

        IconButton {
            icon: Icons.add
            onClicked: stepper.step(1)
        }
    }

    component Toggle: RowLayout {
        id: toggle

        property string label: ""
        property bool checked: false

        signal toggled(bool on)

        Layout.fillWidth: true
        spacing: Style.spacing.small

        StyledText {
            Layout.fillWidth: true
            text: toggle.label
            color: Theme.c.on_surface_dim
        }

        Switch {
            checked: toggle.checked
            onToggled: on => toggle.toggled(on)
        }
    }

    component Field: Rectangle {
        id: field

        property string placeholder: ""
        property alias text: input.text

        signal accepted

        Layout.fillWidth: true
        implicitHeight: Style.iconSize + 2 * Style.padding.small
        radius: Math.min(height / 2, Style.rounding.normal)
        color: Theme.layer(2)

        TextInput {
            id: input

            anchors.fill: parent
            anchors.leftMargin: Style.padding.larger
            anchors.rightMargin: Style.padding.larger
            verticalAlignment: TextInput.AlignVCenter
            color: Theme.c.on_surface
            font.family: Theme.fontMono
            font.pixelSize: Theme.fontSize
            clip: true
            onAccepted: field.accepted()
        }

        StyledText {
            anchors.fill: input
            visible: input.text === "" && !input.activeFocus
            text: field.placeholder
            color: Theme.c.on_surface_dim
        }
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

                Rectangle {
                    id: canvas

                    // Frozen while dragging, so the scale does not shift
                    // under the pointer as the bounds grow.
                    property bool dragging: false
                    // Where the dragged output will land, in canvas pixels.
                    property rect ghost: Qt.rect(0, 0, 0, 0)
                    property rect frozen: Qt.rect(0, 0, 1, 1)
                    readonly property rect live: {
                        const rs = root.placed.map(root.rect);
                        if (rs.length === 0)
                            return Qt.rect(0, 0, 1920, 1080);
                        const x0 = Math.min(...rs.map(r => r.x)), y0 = Math.min(...rs.map(r => r.y));
                        const x1 = Math.max(...rs.map(r => r.x + r.width)), y1 = Math.max(...rs.map(r => r.y + r.height));
                        return Qt.rect(x0, y0, x1 - x0, y1 - y0);
                    }
                    readonly property rect bounds: canvas.dragging ? canvas.frozen : canvas.live
                    readonly property real pad: Style.padding.large * 2
                    readonly property real fit: Math.min((canvas.width - 2 * canvas.pad) / canvas.bounds.width, (canvas.height - 2 * canvas.pad) / canvas.bounds.height)
                    // Centres the layout in the canvas.
                    readonly property point origin: Qt.point((canvas.width - canvas.bounds.width * canvas.fit) / 2, (canvas.height - canvas.bounds.height * canvas.fit) / 2)

                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.round(width * 0.5)
                    radius: Style.rounding.normal
                    color: Theme.layer(1)

                    Repeater {
                        model: root.placed

                        Rectangle {
                            id: tile

                            required property var modelData
                            readonly property rect r: root.rect(tile.modelData)
                            // The pointer's offset while dragging, in canvas pixels,
                            // and where the output would land from there.
                            property point drag: Qt.point(0, 0)
                            property point landing: Qt.point(0, 0)
                            readonly property bool chosen: tile.modelData.name === root.selected

                            x: canvas.origin.x + (tile.r.x - canvas.bounds.x) * canvas.fit + tile.drag.x
                            y: canvas.origin.y + (tile.r.y - canvas.bounds.y) * canvas.fit + tile.drag.y
                            z: handler.active ? 1 : 0
                            width: tile.r.width * canvas.fit - 2
                            height: tile.r.height * canvas.fit - 2
                            radius: Style.rounding.small
                            color: tile.chosen ? Theme.fade(Theme.c.primary, 0.3) : Theme.layer(3)
                            border.width: tile.chosen ? 2 : Theme.border
                            border.color: tile.chosen ? Theme.c.primary : Theme.c.border

                            ColumnLayout {
                                anchors.centerIn: parent
                                width: parent.width - 2 * Style.padding.small
                                spacing: 0

                                StyledText {
                                    Layout.fillWidth: true
                                    horizontalAlignment: Text.AlignHCenter
                                    text: tile.modelData.name
                                    font.bold: true
                                    elide: Text.ElideRight
                                }

                                StyledText {
                                    Layout.fillWidth: true
                                    horizontalAlignment: Text.AlignHCenter
                                    text: [tile.modelData.mode.replace(/@.*/, "")].concat(tile.modelData.name === Theme.primaryScreen?.name ? ["primary"] : [], tile.modelData.name === root.host ? ["here"] : []).join(" · ")
                                    font.pixelSize: Style.fontSizes.small
                                    color: Theme.c.on_surface_dim
                                    elide: Text.ElideRight
                                }
                            }

                            TapHandler {
                                onTapped: root.selected = tile.modelData.name
                            }

                            DragHandler {
                                id: handler

                                target: null
                                onActiveChanged: {
                                    if (handler.active) {
                                        tile.landing = Qt.point(tile.modelData.x, tile.modelData.y);
                                        canvas.ghost = Qt.rect(tile.x, tile.y, tile.width, tile.height);
                                        canvas.frozen = canvas.live;
                                        canvas.dragging = true;
                                        root.selected = tile.modelData.name;
                                        return;
                                    }
                                    const to = tile.landing;
                                    tile.drag = Qt.point(0, 0);
                                    canvas.dragging = false;
                                    if (to.x !== tile.modelData.x || to.y !== tile.modelData.y)
                                        root.edit(tile.modelData.name, {
                                            "x": to.x,
                                            "y": to.y
                                        });
                                }
                                // Snapped as it moves, so the tile shows where it will land.
                                // The tile follows the pointer, and jumps onto its
                                // landing spot only when the pointer is close to it.
                                onTranslationChanged: {
                                    if (!handler.active)
                                        return;
                                    const f = canvas.fit, near = 24;
                                    const raw = Qt.point(tile.r.x + handler.translation.x / f, tile.r.y + handler.translation.y / f);
                                    tile.landing = root.settle(tile.modelData.name, raw.x, raw.y, near / f);
                                    const close = Math.hypot(tile.landing.x - raw.x, tile.landing.y - raw.y) * f < near;
                                    const shown = close ? tile.landing : raw;
                                    tile.drag = Qt.point((shown.x - tile.r.x) * f, (shown.y - tile.r.y) * f);
                                    canvas.ghost = Qt.rect(canvas.origin.x + (tile.landing.x - canvas.bounds.x) * f, canvas.origin.y + (tile.landing.y - canvas.bounds.y) * f, tile.width, tile.height);
                                }
                            }
                        }
                    }

                    Shape {
                        x: canvas.ghost.x
                        y: canvas.ghost.y
                        width: canvas.ghost.width
                        height: canvas.ghost.height
                        visible: canvas.dragging
                        preferredRendererType: Shape.CurveRenderer

                        ShapePath {
                            strokeColor: Theme.c.primary
                            strokeWidth: 2
                            strokeStyle: ShapePath.DashLine
                            dashPattern: [4, 3]
                            fillColor: "transparent"

                            PathRectangle {
                                width: canvas.ghost.width
                                height: canvas.ghost.height
                                radius: Style.rounding.small
                            }
                        }
                    }

                    StyledText {
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        anchors.margins: Style.padding.normal
                        text: "Drag to arrange; the outline shows where it will land."
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }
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
            Flickable {
                Layout.fillWidth: true
                Layout.preferredWidth: 2
                Layout.alignment: Qt.AlignTop
                // The rest of the panel is about this tall, around the columns.
                Layout.preferredHeight: Math.min(controls.implicitHeight, Math.max(canvas.height, root.maxHeight - Theme.fontSize * 14))
                contentHeight: controls.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                visible: root.sel !== null

                ColumnLayout {
                    id: controls

                    readonly property var c: root.sel ?? Monitors.cfgOf({
                        "name": "",
                        "width": 0,
                        "x": 0,
                        "y": 0,
                        "scale": 1,
                        "transform": 0,
                        "disabled": true
                    })
                    readonly property var info: root.selInfo
                    readonly property var mode: root.parse(controls.c.mode, controls.info)
                    readonly property string res: controls.mode.w + "x" + controls.mode.h
                    readonly property var resList: root.resolutions(controls.info)
                    readonly property var rateList: root.rates(controls.info, controls.res)
                    readonly property var scaleList: root.scales(controls.mode.w, controls.mode.h)
                    readonly property bool on: !controls.c.disabled
                    readonly property bool mirroring: controls.c.mirror !== ""

                    function set(changes: var): void {
                        root.edit(root.selected, changes);
                    }

                    function setMode(res: string, rate: real): void {
                        controls.set({
                            "mode": res + "@" + rate.toFixed(2)
                        });
                    }

                    width: parent.width
                    spacing: Style.spacing.small

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Style.spacing.normal

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0

                            StyledText {
                                Layout.fillWidth: true
                                text: root.selected
                                font.pixelSize: Style.fontSizes.larger
                                font.bold: true
                            }

                            StyledText {
                                Layout.fillWidth: true
                                text: controls.info?.description ?? ""
                                font.pixelSize: Style.fontSizes.small
                                color: Theme.c.on_surface_dim
                                elide: Text.ElideRight
                            }
                        }

                        Switch {
                            checked: controls.on
                            onToggled: on => {
                                if (!on) {
                                    controls.set({
                                        "disabled": true
                                    });
                                    return;
                                }
                                // Back on: to the right of the rest.
                                controls.set({
                                    "disabled": false,
                                    "x": Math.round(canvas.live.x + canvas.live.width),
                                    "y": Math.round(canvas.live.y)
                                });
                            }
                        }
                    }

                    Chip {
                        visible: controls.on
                        glyph: Icons.special
                        text: root.selected === Theme.primaryScreen?.name ? "Primary" : "Make primary"
                        selected: root.selected === Theme.primaryScreen?.name
                        enabled: !selected
                        onClicked: Monitors.setPrimary(root.selected)
                    }

                    Stepper {
                        visible: controls.on && !controls.mirroring
                        label: "Resolution"
                        value: controls.res.replace("x", "×")
                        onStep: delta => {
                            const res = root.stepIn(controls.resList, controls.res, delta);
                            const rates = root.rates(controls.info, res);
                            const closest = rates.reduce((a, b) => Math.abs(b - controls.mode.r) < Math.abs(a - controls.mode.r) ? b : a, rates[0] ?? 60);
                            controls.setMode(res, closest);
                        }
                    }

                    StyledText {
                        visible: controls.on && !controls.mirroring
                        text: "Refresh rate"
                        color: Theme.c.on_surface_dim
                    }

                    Flow {
                        Layout.fillWidth: true
                        visible: controls.on && !controls.mirroring
                        spacing: Style.spacing.small

                        Repeater {
                            model: controls.rateList

                            Chip {
                                required property real modelData

                                text: modelData.toFixed(modelData % 1 < 0.005 || modelData % 1 > 0.995 ? 0 : 2) + " Hz"
                                selected: Math.abs(modelData - controls.mode.r) < 0.05
                                onClicked: controls.setMode(controls.res, modelData)
                            }
                        }
                    }

                    Stepper {
                        visible: controls.on && !controls.mirroring
                        label: "Scale"
                        value: Math.round(controls.c.scale * 100) + " %"
                        onStep: delta => {
                            const list = controls.scaleList;
                            const near = list.reduce((best, s, i) => Math.abs(s - controls.c.scale) < Math.abs(list[best] - controls.c.scale) ? i : best, 0);
                            const s = list[Math.max(0, Math.min(list.length - 1, near + delta))];
                            if (s !== undefined)
                                controls.set({
                                    "scale": +s.toFixed(6)
                                });
                        }
                    }

                    StyledText {
                        Layout.fillWidth: true
                        visible: controls.on && !controls.mirroring
                        readonly property var size: root.logical(controls.c)
                        text: "Looks like " + size.w + "×" + size.h
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }

                    Stepper {
                        visible: controls.on && !controls.mirroring
                        label: "Rotation"
                        value: (controls.c.transform % 4) * 90 + "°"
                        onStep: delta => controls.set({
                                "transform": (controls.c.transform % 4 + delta + 4) % 4 + (controls.c.transform >= 4 ? 4 : 0)
                            })
                    }

                    Toggle {
                        visible: controls.on && !controls.mirroring
                        label: "Flipped"
                        checked: controls.c.transform >= 4
                        onToggled: on => controls.set({
                                "transform": controls.c.transform % 4 + (on ? 4 : 0)
                            })
                    }

                    Stepper {
                        visible: controls.on
                        readonly property var choices: [""].concat(Object.keys(root.pending).filter(n => n !== root.selected && !root.pending[n].disabled))
                        label: "Mirror"
                        value: controls.c.mirror === "" ? "none" : controls.c.mirror
                        onStep: delta => controls.set({
                                "mirror": root.stepIn(choices, controls.c.mirror, delta)
                            })
                    }

                    Toggle {
                        visible: controls.on
                        label: "Variable refresh rate"
                        checked: controls.c.vrr
                        onToggled: on => controls.set({
                                "vrr": on
                            })
                    }

                    Toggle {
                        visible: controls.on
                        label: "10-bit colour"
                        checked: controls.c.bitdepth === 10
                        onToggled: on => controls.set({
                                "bitdepth": on ? 10 : 8
                            })
                    }

                    // Live, not applied: and not on the monitor showing this,
                    // which nothing but another screen could turn back on.
                    Toggle {
                        visible: controls.on
                        enabled: root.selected !== root.host
                        opacity: enabled ? 1 : 0.4
                        label: "Screen off"
                        checked: controls.info?.dpmsStatus === false
                        onToggled: on => Monitors.dpms(root.selected, !on)
                    }

                    StyledText {
                        Layout.fillWidth: true
                        visible: (controls.info?.physicalWidth ?? 0) > 0
                        text: controls.info ? controls.info.physicalWidth + " × " + controls.info.physicalHeight + " mm, " + Math.round(controls.mode.w / (controls.info.physicalWidth / 25.4)) + " dpi" : ""
                        font.pixelSize: Style.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }

                    Chip {
                        visible: controls.on
                        glyph: root.advanced ? Icons.remove : Icons.add
                        text: "Colour and custom mode"
                        onClicked: root.advanced = !root.advanced
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: controls.on && root.advanced
                        spacing: Style.spacing.small

                        StyledText {
                            text: "Custom mode, as WIDTHxHEIGHT@HZ"
                            color: Theme.c.on_surface_dim
                        }

                        Field {
                            placeholder: controls.c.mode
                            onAccepted: {
                                const t = text.trim();
                                if (/^\d+x\d+@\d+(\.\d+)?$/.test(t) && t !== controls.c.mode)
                                    controls.set({
                                        "mode": t
                                    });
                                text = "";
                            }
                        }

                        Stepper {
                            label: "Colour"
                            value: controls.c.cm
                            onStep: delta => controls.set({
                                    "cm": root.stepIn(Monitors.colourPresets, controls.c.cm, delta)
                                })
                        }

                        Repeater {
                            // [key, label, step, min, max]
                            model: controls.c.cm.startsWith("hdr") ? [["sdrbrightness", "SDR brightness", 0.05, 0.5, 2], ["sdrsaturation", "SDR saturation", 0.05, 0.5, 2], ["sdr_min_luminance", "SDR black, nits", 0.05, 0, 1], ["sdr_max_luminance", "SDR white, nits", 10, 80, 1000]] : []

                            Stepper {
                                required property var modelData

                                label: modelData[1]
                                value: (+controls.c[modelData[0]]).toFixed(modelData[2] < 1 ? 2 : 0)
                                onStep: delta => controls.set({
                                        [modelData[0]]: +Math.max(modelData[3], Math.min(modelData[4], controls.c[modelData[0]] + delta * modelData[2])).toFixed(2)
                                    })
                            }
                        }

                        StyledText {
                            text: "ICC profile"
                            color: Theme.c.on_surface_dim
                        }

                        Field {
                            placeholder: controls.c.icc === "" ? "/path/to/profile.icc" : controls.c.icc
                            onAccepted: {
                                const t = text.trim();
                                if (t === "" || t === controls.c.icc)
                                    return;
                                root.icc = Object.assign({}, root.icc, {
                                    [root.selected]: t
                                });
                                controls.set({
                                    "icc": t
                                });
                                text = "";
                            }
                        }
                    }
                }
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
