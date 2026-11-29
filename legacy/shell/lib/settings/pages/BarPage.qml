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

    readonly property var hiddenIds: Array.from(Settings.bar.hidden)

    // One module list of Settings.bar by its key: "modules", or "mini" for
    // the short bar. A hidden module keeps its place in the list but is
    // listed under Hidden instead.
    component ModuleList: ColumnLayout {
        id: list

        required property string key
        required property string title

        property bool adding: false

        // Shown modules with their place in the list.
        readonly property var shown: {
            const out = [];
            Settings.bar[list.key].forEach((id, index) => {
                if (!Settings.isHidden(id))
                    out.push({
                        "id": id,
                        "index": index
                    });
            });
            return out;
        }

        // Catalogue modules not in the list yet; a spacer can be added again.
        readonly property var available: BarItems.modules.filter(item => item.id === "spacer" || !Settings.bar[list.key].includes(item.id))

        // Swaps entry `k` of `shown` with the one `by` places further.
        function move(k: int, by: int): void {
            const a = list.shown[k].index;
            const b = list.shown[k + by].index;
            const ids = Array.from(Settings.bar[list.key]);
            [ids[a], ids[b]] = [ids[b], ids[a]];
            Settings.bar[list.key] = ids;
        }

        function remove(index: int): void {
            Settings.bar[list.key] = Array.from(Settings.bar[list.key]).filter((id, i) => i !== index);
        }

        function add(id: string): void {
            Settings.bar[list.key] = Array.from(Settings.bar[list.key]).concat([id]);
            list.adding = false;
        }

        Layout.fillWidth: true
        spacing: Style.spacing.normal

        SectionHeader {
            text: list.title

            IconButton {
                icon: list.adding ? Icons.close : Icons.add
                onClicked: list.adding = !list.adding
            }
        }

        Flow {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            visible: list.adding
            spacing: Style.spacing.small

            Repeater {
                model: list.available

                delegate: Chip {
                    required property var modelData

                    glyph: modelData.icon
                    text: modelData.title
                    onClicked: list.add(modelData.id)
                }
            }
        }

        Repeater {
            model: list.shown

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
                    onClicked: list.move(row.index, -1)
                }

                IconButton {
                    icon: Icons.expand
                    enabled: row.index < list.shown.length - 1
                    onClicked: list.move(row.index, 1)
                }

                IconButton {
                    icon: Icons.close
                    onClicked: list.remove(row.modelData.index)
                }
            }
        }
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

        Chip {
            text: "Split"
            selected: Settings.bar.screens === "split"
            onClicked: Settings.bar.screens = "split"
        }
    }

    ModuleList {
        key: "modules"
        title: "Modules"
    }

    ModuleList {
        visible: Settings.bar.screens === "split"
        key: "mini"
        title: "Other screens"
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
