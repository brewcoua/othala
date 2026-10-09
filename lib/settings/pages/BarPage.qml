import QtQuick
import QtQuick.Layouts
import qs.lib
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.bar
import qs.services

SettingsPage {
    id: root

    title: "Bar & icons"

    property bool adding: false

    // Shown modules with their place in `bar.modules`: a hidden one keeps its
    // place there but is listed under Hidden instead.
    readonly property var shown: {
        const out = [];
        Settings.bar.modules.forEach((id, index) => {
            if (!Settings.isHidden(id))
                out.push({
                    "id": id,
                    "index": index
                });
        });
        return out;
    }

    // Catalogue modules not on the bar yet; a spacer can be added again.
    readonly property var available: BarItems.modules.filter(item => item.id === "spacer" || !Settings.bar.modules.includes(item.id))

    readonly property var hiddenIds: Array.from(Settings.bar.hidden)

    // Swaps entry `k` of `shown` with the one `by` places further.
    function move(k: int, by: int): void {
        const a = root.shown[k].index;
        const b = root.shown[k + by].index;
        const list = Array.from(Settings.bar.modules);
        [list[a], list[b]] = [list[b], list[a]];
        Settings.bar.modules = list;
    }

    function remove(index: int): void {
        Settings.bar.modules = Array.from(Settings.bar.modules).filter((id, i) => i !== index);
    }

    function add(id: string): void {
        Settings.bar.modules = Array.from(Settings.bar.modules).concat([id]);
        root.adding = false;
    }

    SectionHeader {
        text: "Position"
    }

    EdgePicker {
        Layout.leftMargin: Style.padding.normal
        edge: Settings.bar.edge
        onPicked: edge => Settings.bar.edge = edge
    }

    SectionHeader {
        text: "Screens"
    }

    RowLayout {
        Layout.leftMargin: Style.padding.normal
        spacing: Style.spacing.small

        Chip {
            text: "All screens"
            selected: Settings.bar.screens === "all"
            onClicked: Settings.bar.screens = "all"
        }

        Chip {
            text: "Primary only"
            selected: Settings.bar.screens === "primary"
            onClicked: Settings.bar.screens = "primary"
        }
    }

    SectionHeader {
        text: "Modules"

        IconButton {
            icon: root.adding ? Icons.close : Icons.add
            onClicked: root.adding = !root.adding
        }
    }

    Flow {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: root.adding
        spacing: Style.spacing.small

        Repeater {
            model: root.available

            delegate: Chip {
                required property var modelData

                glyph: modelData.icon
                text: modelData.title
                onClicked: root.add(modelData.id)
            }
        }
    }

    Repeater {
        model: root.shown

        delegate: ListItem {
            id: row

            required property var modelData
            required property int index

            readonly property var item: BarItems.find(row.modelData.id)

            Layout.fillWidth: true
            icon: row.item.icon
            title: row.item.title

            IconButton {
                icon: Icons.collapse
                enabled: row.index > 0
                onClicked: root.move(row.index, -1)
            }

            IconButton {
                icon: Icons.expand
                enabled: row.index < root.shown.length - 1
                onClicked: root.move(row.index, 1)
            }

            IconButton {
                icon: Icons.close
                onClicked: root.remove(row.modelData.index)
            }
        }
    }

    SectionHeader {
        text: "Status icons"
    }

    Repeater {
        model: BarItems.status

        delegate: ListItem {
            id: statusRow

            required property var modelData

            Layout.fillWidth: true
            icon: modelData.icon
            title: modelData.title
            onClicked: Settings.setHidden(modelData.id, !Settings.isHidden(modelData.id))

            Switch {
                checked: !Settings.isHidden(statusRow.modelData.id)
                onToggled: on => Settings.setHidden(statusRow.modelData.id, !on)
            }
        }
    }

    SectionHeader {
        text: "Hidden"
        visible: root.hiddenIds.length > 0
    }

    Repeater {
        model: root.hiddenIds

        delegate: ListItem {
            id: hiddenRow

            required property string modelData

            readonly property var item: BarItems.find(hiddenRow.modelData)

            Layout.fillWidth: true
            icon: hiddenRow.item.icon
            title: hiddenRow.item.title

            Chip {
                text: "Show"
                onClicked: Settings.setHidden(hiddenRow.modelData, false)
            }
        }
    }

    SectionHeader {
        text: "Appearance"
    }

    RowLayout {
        Layout.leftMargin: Style.padding.normal
        spacing: Style.spacing.small

        Chip {
            text: "Comfortable"
            selected: Settings.density === "comfortable"
            onClicked: Settings.density = "comfortable"
        }

        Chip {
            text: "Compact"
            selected: Settings.density === "compact"
            onClicked: Settings.density = "compact"
        }
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.clock
        title: "24-hour clock"
        onClicked: Settings.clock24h = !Settings.clock24h

        Switch {
            checked: Settings.clock24h
            onToggled: on => Settings.clock24h = on
        }
    }
}
