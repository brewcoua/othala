// The keyboard: its layouts (and the variant of each), a few options, the
// repeat, and a field to try it in. `input.kb_layout` and `input.kb_variant`
// are comma-joined lists that line up, so every change to one writes both.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    // The defaults when unset: config/stow/hypr/.config/hypr/conf.d/30-input.lua
    readonly property string defaultLayout: "us"
    readonly property int defaultDelay: 400
    readonly property int defaultRate: 30

    // Options worth a switch; the text comes from the xkb rules.
    readonly property var commonOptions: ["caps:escape", "ctrl:nocaps", "compose:ralt", "grp:alt_shift_toggle"]

    readonly property var layouts: Desktop.get("input.kb_layout", root.defaultLayout).split(",").map(s => s.trim()).filter(s => s !== "")
    readonly property var variants: {
        const set = Desktop.get("input.kb_variant", "").split(",").map(s => s.trim());
        return root.layouts.map((l, i) => set[i] ?? "");
    }
    readonly property var options: Desktop.get("input.kb_options", "").split(",").map(s => s.trim()).filter(s => s !== "")

    property int expanded: -1
    property bool adding: false

    function write(layouts: var, variants: var): void {
        Desktop.set({
            "input.kb_layout": layouts.join(","),
            "input.kb_variant": variants.join(",")
        });
    }

    function move(i: int, to: int): void {
        const l = root.layouts.slice();
        const v = root.variants.slice();
        l.splice(to, 0, l.splice(i, 1)[0]);
        v.splice(to, 0, v.splice(i, 1)[0]);
        root.expanded = -1;
        root.write(l, v);
    }

    function remove(i: int): void {
        const l = root.layouts.slice();
        const v = root.variants.slice();
        l.splice(i, 1);
        v.splice(i, 1);
        root.expanded = -1;
        root.write(l, v);
    }

    function add(code: string): void {
        root.adding = false;
        root.write(root.layouts.concat(code), root.variants.concat(""));
    }

    function setVariant(i: int, code: string): void {
        const v = root.variants.slice();
        v[i] = code;
        root.write(root.layouts, v);
    }

    function toggleOption(option: string, on: bool): void {
        const rest = root.options.filter(o => o !== option);
        Desktop.set({
            "input.kb_options": (on ? rest.concat(option) : rest).join(",")
        });
    }

    Layout.fillWidth: true
    spacing: Style.spacing.normal

    Xkb {
        id: xkb
    }

    SectionHeader {
        text: "Keyboard"

        Chip {
            text: "Reset"
            onClicked: Desktop.unset(["input.kb_layout", "input.kb_variant", "input.kb_options", "input.repeat_delay", "input.repeat_rate"])
        }
    }

    Repeater {
        model: root.layouts

        ColumnLayout {
            id: entry

            required property int index
            required property string modelData

            readonly property string variant: root.variants[index] ?? ""
            readonly property var choices: xkb.variantsOf(modelData)

            Layout.fillWidth: true
            spacing: Style.spacing.small

            ListItem {
                Layout.fillWidth: true
                icon: Icons.keyboard
                title: xkb.name(entry.modelData)
                subtitle: entry.modelData + (entry.variant === "" ? "" : " (" + entry.variant + ")")
                onClicked: root.expanded = root.expanded === entry.index ? -1 : entry.index

                IconButton {
                    icon: Icons.collapse
                    enabled: entry.index > 0
                    onClicked: root.move(entry.index, entry.index - 1)
                }

                IconButton {
                    icon: Icons.expand
                    enabled: entry.index < root.layouts.length - 1
                    onClicked: root.move(entry.index, entry.index + 1)
                }

                IconButton {
                    icon: Icons.remove
                    enabled: root.layouts.length > 1
                    onClicked: root.remove(entry.index)
                }
            }

            Flow {
                Layout.fillWidth: true
                Layout.leftMargin: Style.padding.normal
                spacing: Style.spacing.small
                visible: root.expanded === entry.index

                Chip {
                    text: "Default"
                    selected: entry.variant === ""
                    onClicked: root.setVariant(entry.index, "")
                }

                Repeater {
                    model: entry.choices

                    Chip {
                        required property var modelData

                        text: modelData.name
                        selected: modelData.code === entry.variant
                        onClicked: root.setVariant(entry.index, modelData.code)
                    }
                }
            }
        }
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.add
        title: "Add a layout"
        onClicked: {
            root.adding = !root.adding;
            search.text = "";
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        spacing: Style.spacing.small
        visible: root.adding

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: Style.iconSize + 2 * Style.padding.small
            radius: Math.min(height / 2, Style.rounding.normal)
            color: Theme.layer(2)

            TextInput {
                id: search

                anchors.fill: parent
                anchors.leftMargin: Style.padding.larger
                anchors.rightMargin: Style.padding.larger
                verticalAlignment: TextInput.AlignVCenter
                color: Theme.c.on_surface
                font.family: Theme.fontUi
                font.pixelSize: Theme.fontSize
                clip: true
                focus: root.adding
            }

            StyledText {
                anchors.fill: search
                visible: search.text === "" && !search.activeFocus
                text: "Search layouts"
                color: Theme.c.on_surface_dim
            }
        }

        Repeater {
            model: {
                const q = search.text.toLowerCase();
                return xkb.layouts.filter(l => !root.layouts.includes(l.code) && (l.name.toLowerCase().includes(q) || l.code.includes(q))).slice(0, 8);
            }

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                title: modelData.name
                subtitle: modelData.code
                onClicked: root.add(modelData.code)
            }
        }
    }

    Repeater {
        model: root.commonOptions.filter(o => xkb.options[o] !== undefined && (!o.startsWith("grp:") || root.layouts.length > 1))

        ListItem {
            required property string modelData

            Layout.fillWidth: true
            title: xkb.options[modelData]
            subtitle: modelData
            onClicked: root.toggleOption(modelData, !root.options.includes(modelData))

            Switch {
                checked: root.options.includes(modelData)
                onToggled: on => root.toggleOption(modelData, on)
            }
        }
    }

    SliderRow {
        icon: Icons.clock
        title: "Repeat delay"
        from: 100
        to: 1000
        step: 25
        value: Desktop.get("input.repeat_delay", root.defaultDelay)
        format: v => v + " ms before a held key repeats"
        onCommitted: v => Desktop.set({
                "input.repeat_delay": v
            })
    }

    SliderRow {
        icon: Icons.repeat
        title: "Repeat rate"
        from: 5
        to: 100
        step: 1
        value: Desktop.get("input.repeat_rate", root.defaultRate)
        format: v => v + " characters per second"
        onCommitted: v => Desktop.set({
                "input.repeat_rate": v
            })
    }

    Rectangle {
        Layout.fillWidth: true
        implicitHeight: Style.iconSize + 2 * Style.padding.small
        radius: Math.min(height / 2, Style.rounding.normal)
        color: Theme.layer(2)

        TextInput {
            id: test

            anchors.fill: parent
            anchors.leftMargin: Style.padding.larger
            anchors.rightMargin: Style.padding.larger
            verticalAlignment: TextInput.AlignVCenter
            color: Theme.c.on_surface
            font.family: Theme.fontUi
            font.pixelSize: Theme.fontSize
            clip: true
        }

        StyledText {
            anchors.fill: test
            visible: test.text === "" && !test.activeFocus
            text: "Type here to try the keyboard"
            color: Theme.c.on_surface_dim
        }
    }
}
