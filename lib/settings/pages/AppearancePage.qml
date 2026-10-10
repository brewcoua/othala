import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets
import qs.lib
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.appearance
import qs.services

SettingsPage {
    id: root

    title: "Appearance"
    tabs: [["presets", "Presets"], ["colours", "Colours"], ["wallpaper", "Wallpaper"], ["shape", "Fonts & shape"]]

    // The applied state, not the previewed one: what the controls show must
    // not move while a slider is dragged.
    readonly property var now: Theme.data
    readonly property var wallpaper: root.now?.wallpaper
    readonly property string mode: root.wallpaper?.mode ?? "duplicate"
    readonly property bool split: root.mode === "split"
    readonly property bool stretch: root.mode === "stretch"
    readonly property bool matching: root.now?.match_wallpaper ?? false
    readonly property real cell: Math.round(Theme.fontSize * 15)

    readonly property var shipped: Appearance.presets.filter(p => p.shipped)
    readonly property var own: Appearance.presets.filter(p => !p.shipped)

    // Under split, the monitor a picked wallpaper goes to.
    property string target: ""
    readonly property var monitors: Quickshell.screens.map(s => s.name)
    readonly property string screen: root.monitors.includes(root.target) ? root.target : (root.monitors[0] ?? "")

    property bool saving: false

    // How the wallpapers are ordered: "fit" (closest to the scheme first),
    // "name", or "preset" (the applied preset's first, then by preset).
    property string order: "fit"

    // The closest to the scheme, badged whatever the order.
    readonly property var fits: root.now === null ? [] : Appearance.ranked.filter(w => (w.colors ?? []).length > 0).slice(0, 6).map(w => w.id)

    // Sorted from the ranked list, so ties keep the fit order.
    readonly property var ordered: {
        const list = Appearance.ranked.slice();
        if (root.order === "name")
            return list.sort((a, b) => a.id.localeCompare(b.id));
        if (root.order === "preset") {
            const key = w => w.themes?.includes(root.now?.preset) ? "" : (w.themes?.[0] ?? "\uffff");
            return list.sort((a, b) => key(a).localeCompare(key(b)));
        }
        return list;
    }

    function applied(path: string, fallback: var): var {
        return Util.get(root.now, path) ?? fallback;
    }

    // An override, else the CLI's default for it.
    function stretchOf(key: string, fallback: var): var {
        return Appearance.tweak(key) ?? fallback;
    }

    function base(path: string): string {
        return path.slice(path.lastIndexOf("/") + 1);
    }

    // Whether `w` is what the target monitor shows now.
    function showing(w: var): bool {
        if (!root.wallpaper)
            return false;
        if (!root.split)
            return root.wallpaper.id === w.id;
        const path = Theme.wallpaperOn(root.now, root.screen);
        return path !== "" && root.base(path) === root.base(w.path);
    }

    component Sub: StyledText {
        Layout.leftMargin: Style.padding.normal
        Layout.topMargin: Style.spacing.small
        font.pixelSize: Style.fontSizes.small
        font.bold: true
        color: Theme.c.on_surface_dim
    }

    // Tiles sized from the page, not from the grid's own width: the layout
    // sizes the grid from its tiles, and a grid that starts hidden would
    // settle at no width at all.
    component Cards: GridLayout {
        readonly property real tile: (root.span - (columns - 1) * columnSpacing) / columns

        Layout.fillWidth: true
        columns: Math.max(1, Math.floor((root.span + columnSpacing) / (root.cell + columnSpacing)))
        columnSpacing: Style.spacing.normal
        rowSpacing: Style.spacing.normal
    }

    // A setting that is one of a few words.
    component Choice: ListItem {
        id: choice

        property string key: ""
        property var options: []
        property var value

        Layout.fillWidth: true

        Repeater {
            model: choice.options

            Chip {
                required property var modelData

                text: modelData[0]
                selected: modelData[1] === choice.value
                onClicked: Appearance.set(choice.key, modelData[1])
            }
        }
    }

    StyledText {
        Layout.fillWidth: true
        visible: Othala.error !== ""
        text: Othala.error
        wrapMode: Text.WordWrap
        color: Theme.c.error
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "presets"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Presets"

            Chip {
                glyph: Icons.save
                text: "Save current look as…"
                selected: root.saving
                onClicked: root.saving = !root.saving
            }
        }

        NamePrompt {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            visible: root.saving
            verb: "Save"
            placeholder: "preset name"
            replaces: true
            taken: root.own.map(p => p.preset)
            onSubmitted: name => {
                Appearance.savePreset(name);
                root.saving = false;
            }
            onCancelled: root.saving = false
        }

        Cards {
            id: shippedGrid

            Repeater {
                model: root.shipped

                PresetCard {
                    required property var modelData

                    Layout.preferredWidth: shippedGrid.tile
                    preset: modelData
                    active: Appearance.active === modelData.preset
                    onClicked: Appearance.usePreset(modelData.preset)
                }
            }
        }

        Sub {
            visible: root.own.length > 0
            text: "Yours"
        }

        Cards {
            id: ownGrid

            visible: root.own.length > 0

            Repeater {
                model: root.own

                PresetCard {
                    required property var modelData

                    Layout.preferredWidth: ownGrid.tile
                    preset: modelData
                    active: Appearance.active === modelData.preset
                    removable: true
                    onClicked: Appearance.usePreset(modelData.preset)
                    onRemoved: Appearance.removePreset(modelData.preset)
                }
            }
        }

        Repeater {
            model: Appearance.broken

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: Icons.warning
                title: modelData.preset ?? "Unreadable preset"
                subtitle: modelData.error

                IconButton {
                    visible: modelData.preset !== undefined && !modelData.shipped
                    icon: Icons.forget
                    onClicked: Appearance.removePreset(modelData.preset)
                }
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "colours"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Colours"
        }

        ListItem {
            Layout.fillWidth: true
            icon: Icons.wallpaper
            title: "Match wallpaper"
            subtitle: root.matching ? "Colours follow the wallpaper; a scheme sets the terminal's only" : "Colours come from the scheme"
            onClicked: Appearance.set("match_wallpaper", !root.matching)

            Switch {
                checked: root.matching
                onToggled: on => Appearance.set("match_wallpaper", on)
            }
        }

        Repeater {
            model: [["Dark", "dark"], ["Light", "light"]]

            ColumnLayout {
                id: group

                required property var modelData

                readonly property var schemes: Appearance.schemes.filter(s => s.variant === group.modelData[1])

                Layout.fillWidth: true
                visible: group.schemes.length > 0
                spacing: Style.spacing.small

                Sub {
                    text: group.modelData[0]
                }

                Repeater {
                    model: group.schemes

                    SchemeRow {
                        required property var modelData

                        Layout.fillWidth: true
                        scheme: modelData
                        active: root.now?.scheme === modelData.scheme
                    }
                }
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "wallpaper"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Wallpaper"

            Chip {
                visible: root.wallpaper?.override ?? false
                glyph: Icons.undo
                text: "The preset's own"
                onClicked: Appearance.usePreset(root.now.preset)
            }
        }

        Choice {
            icon: Icons.display
            title: "Screens"
            key: "wallpaper_mode"
            value: root.mode
            options: [["Same", "duplicate"], ["One each", "split"], ["Across", "stretch"]]
        }

        ListItem {
            Layout.fillWidth: true
            visible: root.split && root.monitors.length > 1
            icon: Icons.display
            title: "Set wallpaper on"

            Repeater {
                model: root.monitors

                Chip {
                    required property string modelData

                    text: modelData
                    selected: modelData === root.screen
                    onClicked: root.target = modelData
                }
            }
        }

        Choice {
            visible: root.stretch
            icon: Icons.fit
            title: "Stretch fit"
            key: "stretch.fit"
            value: root.stretchOf("stretch.fit", "cover")
            options: [["Cover", "cover"], ["Contain", "contain"]]
        }

        Choice {
            visible: root.stretch
            icon: Icons.fit
            title: "Stretch anchor"
            key: "stretch.anchor"
            value: root.stretchOf("stretch.anchor", "center")
            options: [["Top", "top"], ["Centre", "center"], ["Bottom", "bottom"]]
        }

        ListItem {
            Layout.fillWidth: true
            visible: root.stretch
            icon: Icons.fit
            title: "Stretch by panel size"
            subtitle: "Measure monitors in millimetres, not pixels"
            onClicked: Appearance.set("stretch.physical", !root.stretchOf("stretch.physical", false))

            Switch {
                checked: root.stretchOf("stretch.physical", false)
                onToggled: on => Appearance.set("stretch.physical", on)
            }
        }

        TweakSlider {
            Layout.fillWidth: true
            visible: root.stretch
            icon: Icons.fit
            title: "Stretch bezel"
            key: "stretch.bezel"
            applied: root.stretchOf("stretch.bezel", 0)
            to: 60
            step: 5
            suffix: root.stretchOf("stretch.physical", false) ? " mm" : " px"
        }

        ListItem {
            Layout.fillWidth: true
            icon: Icons.palette
            title: "Order"

            Repeater {
                model: [["Best match", "fit"], ["Name", "name"], ["Preset", "preset"]]

                Chip {
                    required property var modelData

                    text: modelData[0]
                    selected: modelData[1] === root.order
                    onClicked: root.order = modelData[1]
                }
            }
        }

        Cards {
            id: wallpapers

            Repeater {
                model: root.ordered

                Rectangle {
                    id: tile

                    required property var modelData

                    readonly property bool current: root.showing(tile.modelData)

                    Layout.preferredWidth: wallpapers.tile
                    Layout.preferredHeight: wallpapers.tile * 9 / 16
                    radius: Style.rounding.normal
                    color: Theme.layer(1)
                    border.width: tile.current ? 2 : Theme.border
                    border.color: tile.current ? Theme.c.primary : Theme.c.border

                    ClippingRectangle {
                        anchors.fill: parent
                        anchors.margins: tile.border.width
                        radius: Style.rounding.small
                        color: "transparent"

                        Image {
                            anchors.fill: parent
                            fillMode: Image.PreserveAspectCrop
                            asynchronous: true
                            source: "file://" + (tile.modelData.thumb || tile.modelData.path)
                            sourceSize.width: wallpapers.tile
                        }
                    }

                    StateLayer {
                        id: pick

                        onClicked: Appearance.setWallpaper(tile.modelData.path, root.split ? root.screen : "")
                    }

                    // Among the closest to the scheme.
                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.margins: Style.padding.small
                        visible: root.fits.includes(tile.modelData.id)
                        width: badge.implicitWidth + Style.padding.small * 2
                        height: width
                        radius: width / 2
                        color: Theme.fade(Theme.c.base, 0.75)

                        Glyph {
                            id: badge

                            anchors.centerIn: parent
                            text: Icons.palette
                            color: Theme.c.primary
                            font.pixelSize: Style.iconSize
                        }
                    }

                    Tooltip {
                        text: tile.modelData.id
                        visible: pick.containsMouse
                    }
                }
            }
        }

        StyledText {
            Layout.leftMargin: Style.padding.normal
            visible: Appearance.ready && Appearance.wallpapers.length === 0
            text: "No wallpaper installed"
            color: Theme.c.on_surface_dim
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "shape"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Fonts"
        }

        FontPicker {
            Layout.fillWidth: true
            icon: Icons.palette
            title: "Interface font"
            key: "fonts.ui"
            current: root.applied("fonts.ui", "")
        }

        FontPicker {
            Layout.fillWidth: true
            icon: Icons.keyboard
            title: "Monospace font"
            key: "fonts.mono"
            current: root.applied("fonts.mono", "")
        }

        TweakSlider {
            Layout.fillWidth: true
            icon: Icons.zoomIn
            title: "Font size"
            key: "fonts.size"
            path: key
            applied: root.applied(path, 12)
            from: 9
            to: 18
        }

        SectionHeader {
            text: "Shape"
        }

        TweakSlider {
            Layout.fillWidth: true
            icon: Icons.region
            title: "Corner radius"
            key: "shape.radius"
            path: key
            applied: root.applied(path, 0)
            to: 32
            step: 2
        }

        TweakSlider {
            Layout.fillWidth: true
            icon: Icons.region
            title: "Gap"
            key: "shape.gap"
            path: key
            applied: root.applied(path, 6)
            to: 24
            step: 2
        }

        TweakSlider {
            Layout.fillWidth: true
            icon: Icons.region
            title: "Border"
            key: "shape.border"
            path: key
            applied: root.applied(path, 1)
            to: 4
        }

        TweakSlider {
            Layout.fillWidth: true
            icon: Icons.region
            title: "Opacity"
            key: "shape.opacity"
            path: key
            applied: root.applied(path, 1)
            from: 0.6
            to: 1
            step: 0.05
        }

        ListItem {
            Layout.fillWidth: true
            icon: Icons.region
            title: "Blur"
            subtitle: "Blur what is behind translucent surfaces"
            onClicked: Appearance.set("shape.blur", !root.applied("shape.blur", false))

            Switch {
                checked: root.applied("shape.blur", false)
                onToggled: on => Appearance.set("shape.blur", on)
            }
        }
    }
}
