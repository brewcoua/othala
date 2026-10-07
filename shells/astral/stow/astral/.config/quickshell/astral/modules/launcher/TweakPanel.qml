// `>tweak`: every [overrides] key the launcher offers, one row each showing
// its value, edited as a draft. Left and Right change the selected row and
// the shell previews the draft as it grows; Enter hands all of it to the CLI
// at once, and closing the launcher drops it.
//
// The preview patches the applied theme.json, which is faithful for the
// keys that file holds. A theme's own value, matugen's colours and the
// stretched pieces are the CLI's to work out (SPECS.md §4.3), so a reset and
// the colour and stretch rows wait for Enter instead.

import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components

Item {
    id: root

    // The filter: the field after `>tweak `.
    required property string needle

    // `path` is where theme.json holds the value, read for the row and
    // patched for the preview; `waits` keeps a key out of the preview. A
    // number steps `step` at a time from `from` to `to`; `stretch` rows show
    // under that mode only.
    readonly property var settings: [
        {
            "group": "Shape",
            "label": "Corner radius",
            "key": "shape.radius",
            "path": "shape.radius",
            "from": 0,
            "to": 32,
            "step": 2
        },
        {
            "group": "Shape",
            "label": "Gap",
            "key": "shape.gap",
            "path": "shape.gap",
            "from": 0,
            "to": 24,
            "step": 2
        },
        {
            "group": "Shape",
            "label": "Border",
            "key": "shape.border",
            "path": "shape.border",
            "from": 0,
            "to": 4,
            "step": 1
        },
        {
            "group": "Shape",
            "label": "Blur",
            "key": "shape.blur",
            "path": "shape.blur"
        },
        {
            "group": "Shape",
            "label": "Opacity",
            "key": "shape.opacity",
            "path": "shape.opacity",
            "from": 0.6,
            "to": 1,
            "step": 0.05
        },
        {
            "group": "Type and layout",
            "label": "Density",
            "key": "layout.density",
            "path": "layout.density",
            "options": [["Comfortable", "comfortable"], ["Compact", "compact"]]
        },
        {
            "group": "Type and layout",
            "label": "Bar on",
            "key": "layout.bar_screens",
            "path": "layout.bar_screens",
            "fallback": "all",
            "options": [["Every screen", "all"], ["The primary", "primary"]]
        },
        {
            "group": "Type and layout",
            "label": "Font size",
            "key": "fonts.size",
            "path": "fonts.size",
            "from": 9,
            "to": 18,
            "step": 1
        },
        {
            "group": "Colours",
            "label": "Colours from",
            "key": "match_wallpaper",
            "path": "match_wallpaper",
            "waits": true,
            "options": [["The wallpaper", true], ["The scheme", false]]
        },
        {
            "group": "Wallpaper",
            "label": "Screens",
            "key": "wallpaper_mode",
            "path": "wallpaper.mode",
            "options": [["Same", "duplicate"], ["One each", "split"], ["Across", "stretch"]]
        },
        {
            "group": "Wallpaper",
            "label": "Stretch fit",
            "key": "stretch.fit",
            "stretch": true,
            "fallback": "cover",
            "options": [["Cover", "cover"], ["Contain", "contain"]]
        },
        {
            "group": "Wallpaper",
            "label": "Stretch anchor",
            "key": "stretch.anchor",
            "stretch": true,
            "fallback": "center",
            "options": [["Top", "top"], ["Centre", "center"], ["Bottom", "bottom"]]
        },
        {
            "group": "Wallpaper",
            "label": "Stretch bezel",
            "key": "stretch.bezel",
            "stretch": true,
            "fallback": 0,
            "from": 0,
            "to": 60,
            "step": 5
        },
        {
            "group": "Wallpaper",
            "label": "Stretch by panel size",
            "key": "stretch.physical",
            "stretch": true,
            "fallback": false
        }
    ]

    // Key to the value Enter sets, or null for an unset.
    property var draft: ({})
    readonly property int count: Object.keys(root.draft).length
    property int selected: 0

    // A bool, so that the rows (and the view) are rebuilt when it flips and
    // not on every step of the draft.
    readonly property bool stretched: root.value(root.settings.find(s => s.key === "wallpaper_mode")) === "stretch"
    // The keys here that are overridden. Resetting drops these only: an
    // override set elsewhere, such as the scheme `>scheme` pins, stays.
    readonly property var overridden: root.settings.filter(s => Themes.tweak(s.key) !== undefined).map(s => s.key)
    readonly property var rows: {
        const rows = root.settings.filter(s => (!s.stretch || root.stretched) && root.matches(s.group + " " + s.label + " " + s.key));
        if (root.overridden.length > 0 && root.matches("reset these tweaks"))
            rows.push({
                "group": "",
                "label": "Reset these tweaks",
                "key": "",
                "all": true
            });
        return rows;
    }

    readonly property var preview: {
        const shown = root.settings.filter(s => !root.waits(s) && root.draft[s.key] !== undefined && root.draft[s.key] !== null);
        if (Theme.data === null || shown.length === 0)
            return null;
        const next = JSON.parse(JSON.stringify(Theme.data));
        for (const s of shown) {
            const parts = s.path.split(".");
            const last = parts.pop();
            parts.reduce((node, p) => node[p], next)[last] = root.draft[s.key];
        }
        return next;
    }

    readonly property int rowHeight: Theme.iconSize * 2 + Theme.padding.small
    readonly property int headerHeight: Math.round(Theme.fontSize * 2.2)
    readonly property int groups: root.rows.filter((s, i) => root.opens(i)).length

    implicitHeight: list.height + Theme.spacing.small + footer.implicitHeight

    onNeedleChanged: root.selected = 0
    onSelectedChanged: list.positionViewAtIndex(root.selected, ListView.Contain)
    onRowsChanged: root.selected = Math.min(root.selected, Math.max(0, root.rows.length - 1))

    function clear(): void {
        root.draft = {};
        root.selected = 0;
    }

    // Every word of the needle, anywhere in the text.
    function matches(text: string): bool {
        const hay = text.toLowerCase();
        return root.needle.split(/\s+/).every(word => hay.includes(word));
    }

    // Whether row `i` starts a group, and so carries its name.
    function opens(i: int): bool {
        const group = root.rows[i].group;
        return group !== "" && (i === 0 || root.rows[i - 1].group !== group);
    }

    function waits(s: var): bool {
        return s.path === undefined || s.waits === true;
    }

    // What the setting is now: its override, else what the theme gave.
    function applied(s: var): var {
        const tweak = Themes.tweak(s.key);
        if (tweak !== undefined)
            return tweak;
        const value = s.path === undefined ? undefined : s.path.split(".").reduce((node, p) => node?.[p], Theme.data);
        return value !== undefined ? value : s.fallback;
    }

    function value(s: var): var {
        const d = root.draft[s.key];
        return d !== undefined && d !== null ? d : root.applied(s);
    }

    function label(s: var, v: var): string {
        if (s.key === "stretch.bezel")
            return v + (root.value(root.settings.find(t => t.key === "stretch.physical")) ? " mm" : " px");
        return String(v);
    }

    // Stepping back to the applied value is no change at all.
    function put(s: var, v: var): void {
        const draft = Object.assign({}, root.draft);
        if (v === root.applied(s))
            delete draft[s.key];
        else
            draft[s.key] = v;
        root.draft = draft;
    }

    function move(delta: int): void {
        const count = root.rows.length;
        if (count > 0)
            root.selected = (root.selected + delta + count) % count;
    }

    // The next choice, the next number on the grid (a theme's radius of 25
    // steps to 24 or 26), or the other side of a switch.
    function adjust(delta: int): void {
        const s = root.rows[root.selected];
        if (s === undefined || s.all)
            return;
        const now = root.value(s);
        if (s.options !== undefined) {
            const i = s.options.findIndex(o => o[1] === now);
            root.put(s, s.options[i < 0 ? 0 : Math.max(0, Math.min(s.options.length - 1, i + delta))][1]);
        } else if (s.step !== undefined) {
            const n = ((now ?? s.from) - s.from) / s.step;
            const k = delta > 0 ? Math.floor(n + 1e-6) + 1 : Math.ceil(n - 1e-6) - 1;
            root.put(s, Math.max(s.from, Math.min(s.to, Math.round((s.from + k * s.step) * 100) / 100)));
        } else {
            root.put(s, !now);
        }
    }

    // Back to the theme's own on Enter; nothing to do when not overridden.
    function reset(): void {
        const s = root.rows[root.selected];
        if (s === undefined || s.all)
            return;
        const draft = Object.assign({}, root.draft);
        if (Themes.tweak(s.key) !== undefined)
            draft[s.key] = null;
        else
            delete draft[s.key];
        root.draft = draft;
    }

    // On "Reset these tweaks", that; anywhere else, the draft.
    function commit(): void {
        const s = root.rows[root.selected];
        if (s !== undefined && s.all) {
            root.draft = {};
            Themes.apply([], root.overridden);
            return;
        }
        const sets = [], unsets = [];
        for (const key in root.draft) {
            if (root.draft[key] === null)
                unsets.push(key);
            else
                sets.push(key, String(root.draft[key]));
        }
        root.draft = {};
        Themes.apply(sets, unsets);
    }

    ListView {
        id: list

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top

        height: Math.max(root.rowHeight, Math.min(root.rowHeight * 9, root.rows.length * root.rowHeight + root.groups * root.headerHeight))
        clip: true
        model: root.rows

        // A new model starts at the top.
        onModelChanged: Qt.callLater(list.positionViewAtIndex, root.selected, ListView.Contain)

        delegate: Column {
            id: entry

            required property int index
            required property var modelData

            readonly property var value: entry.modelData.all ? undefined : root.value(entry.modelData)
            readonly property var drafted: root.draft[entry.modelData.key]

            width: list.width

            Item {
                width: entry.width
                height: root.opens(entry.index) ? root.headerHeight : 0
                visible: height > 0

                SectionHeader {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    text: entry.modelData.group
                }
            }

            Rectangle {
                width: entry.width
                height: root.rowHeight
                radius: Theme.rounding.normal
                color: root.selected === entry.index ? Theme.layer(3) : "transparent"

                StateLayer {
                    onEntered: root.selected = entry.index
                    onClicked: {
                        root.selected = entry.index;
                        if (entry.modelData.all)
                            root.commit();
                    }
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.padding.normal
                    anchors.rightMargin: Theme.padding.normal
                    spacing: Theme.spacing.normal

                    StyledText {
                        Layout.fillWidth: true
                        text: entry.modelData.label
                        elide: Text.ElideRight
                    }

                    StyledText {
                        visible: entry.drafted !== undefined
                        text: entry.drafted === null ? "theme's own on Enter" : root.waits(entry.modelData) ? "applies on Enter" : "changed"
                        color: Theme.c.primary
                        font.pixelSize: Theme.fontSizes.small
                    }

                    IconButton {
                        visible: !entry.modelData.all && Themes.tweak(entry.modelData.key) !== undefined
                        icon: Icons.undo
                        onClicked: {
                            root.selected = entry.index;
                            root.reset();
                        }
                    }

                    Row {
                        visible: entry.modelData.options !== undefined
                        spacing: Theme.spacing.small

                        Repeater {
                            model: entry.modelData.options ?? []

                            delegate: Chip {
                                id: chip

                                required property var modelData

                                text: chip.modelData[0]
                                selected: entry.value === chip.modelData[1]
                                onClicked: {
                                    root.selected = entry.index;
                                    root.put(entry.modelData, chip.modelData[1]);
                                }
                            }
                        }
                    }

                    Switch {
                        visible: !entry.modelData.all && entry.modelData.options === undefined && entry.modelData.step === undefined
                        checked: entry.value === true
                        onToggled: on => {
                            root.selected = entry.index;
                            root.put(entry.modelData, on);
                        }
                    }

                    RowLayout {
                        visible: entry.modelData.step !== undefined
                        spacing: Theme.spacing.small

                        IconButton {
                            icon: Icons.remove
                            onClicked: {
                                root.selected = entry.index;
                                root.adjust(-1);
                            }
                        }

                        StyledText {
                            Layout.minimumWidth: Math.round(Theme.fontSize * 4)
                            horizontalAlignment: Text.AlignHCenter
                            text: entry.modelData.step !== undefined ? root.label(entry.modelData, entry.value) : ""
                        }

                        IconButton {
                            icon: Icons.add
                            onClicked: {
                                root.selected = entry.index;
                                root.adjust(1);
                            }
                        }
                    }
                }
            }
        }

        StyledText {
            anchors.centerIn: parent
            visible: root.rows.length === 0
            text: "Nothing matches"
            color: Theme.c.on_surface_dim
        }
    }

    StyledText {
        id: footer

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: list.bottom
        anchors.topMargin: Theme.spacing.small
        anchors.leftMargin: Theme.padding.normal

        text: root.count > 0 ? root.count + (root.count === 1 ? " change" : " changes") + " · Enter applies · Esc discards" : "Left and Right change the value · Delete goes back to the theme's own"
        color: Theme.c.on_surface_dim
        font.pixelSize: Theme.fontSizes.small
        elide: Text.ElideRight
    }
}
