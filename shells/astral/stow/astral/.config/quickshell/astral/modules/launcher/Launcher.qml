// The application launcher, and the `>` commands (Commands.qml).
//
// Rises out of the frame's bottom edge (modules/drawers/Drawers.qml), which
// gives it keyboard focus while it is open. The list is rebuilt on
// every keystroke from DesktopEntries, which is cheap enough at a few
// hundred entries and means a freshly installed application is findable
// immediately. Best match sits nearest the search field, at the bottom.
//
// Applications and commands share one row shape (Commands.qml says which
// fields), so the list, the keys and Enter treat them alike. The selected
// row's theme, if it has one, is what Theme.preview shows. `>tweak` is the
// exception: a panel of settings rather than rows to pick (TweakPanel.qml).

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets
import qs.services
import qs.components

FocusScope {
    id: root

    property bool shown: false
    // Rows visible at once; more scroll.
    readonly property int rows: 7
    readonly property bool command: query.text.startsWith(">")
    // The command whose rows are showing, or "" for applications and the
    // command list.
    readonly property string mode: root.command && !commands.listing ? commands.name : ""
    readonly property bool carousel: root.mode === "wallpaper"
    readonly property bool tweaking: root.mode === "tweak"
    // `>wallpaper` as a grid rather than a strip; each opening starts as a
    // strip.
    property bool grid: false
    // Themes and presets are told apart by their wallpapers, so their rows
    // are tall enough to show them.
    readonly property bool looks: root.mode === "theme" || root.mode === "preset"
    readonly property int rowHeight: root.looks ? Theme.iconSize * 4 : Theme.iconSize * 2 + Theme.padding.small

    readonly property var results: root.command ? commands.results : Apps.search(query.text).map(entry => ({
                "app": entry.icon,
                "title": entry.name,
                "subtitle": entry.genericName || entry.comment || "",
                "run": () => entry.execute()
            }))
    property int selected: 0

    readonly property var previewed: {
        if (root.tweaking)
            return root.shown ? panel.preview : null;
        const row = root.results[root.selected];
        return root.shown && row !== undefined && row.preview ? row.preview : null;
    }

    implicitWidth: Math.round(Theme.fontSize * (root.carousel ? 80 : root.looks || root.tweaking ? 56 : 44))
    implicitHeight: search.height + (root.carousel ? (root.grid ? gallery.height : wallpapers.height) : root.tweaking ? panel.height : list.height) + (status.visible ? status.height + Theme.spacing.small : 0) + Theme.spacing.small + 2 * Theme.padding.large

    Behavior on implicitWidth {
        Anim {
            duration: Theme.anim.durations.small
        }
    }

    Behavior on implicitHeight {
        Anim {
            duration: Theme.anim.durations.small
        }
    }

    // Ui.prompt opens on a command, which is how Mod+O lands on `>theme `.
    // Closing drops a tweak draft, as Esc promises.
    onShownChanged: {
        panel.clear();
        if (root.shown) {
            root.grid = false;
            query.text = Ui.launcherText;
            Ui.launcherText = "";
            root.pick();
        }
    }

    // A command opens on what is applied, so opening it previews nothing
    // new; a filter starts from the best match.
    function pick(): void {
        root.selected = commands.needle === "" ? Math.max(0, root.results.findIndex(row => row.current === true)) : 0;
    }

    // A rebuild under the same query (an apply rewrote theme.json) keeps the
    // selection, and with it the preview.
    onResultsChanged: root.selected = Math.min(root.selected, Math.max(0, root.results.length - 1))

    // While an apply runs the preview stays put, even past closing: dropping
    // back to the old theme until theme.json catches up is a flicker.
    onPreviewedChanged: {
        if (root.previewed !== null || !Themes.busy)
            Theme.preview = root.previewed;
    }

    Connections {
        target: Themes

        function onBusyChanged(): void {
            if (!Themes.busy)
                Theme.preview = root.previewed;
        }
    }

    Commands {
        id: commands

        text: query.text
    }

    function move(delta: int): void {
        const count = root.results.length;
        if (count === 0)
            return;
        root.selected = (root.selected + delta + count) % count;
    }

    // A row up or down the grid, stopping at its edges; down from the last
    // row goes back to the strip.
    function step(rows: int): void {
        const last = Math.floor((root.results.length - 1) / gallery.columns);
        if (rows > 0 && Math.floor(root.selected / gallery.columns) >= last)
            root.grid = false;
        else
            root.selected = Math.max(0, Math.min(root.results.length - 1, root.selected + rows * gallery.columns));
    }

    function launch(): void {
        const row = root.results[root.selected];
        if (row === undefined)
            return;
        if (row.complete !== undefined) {
            query.text = row.complete;
            return;
        }
        if (!row.keep)
            Ui.closeAll();
        row.run();
    }

    ListView {
        id: list

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Theme.padding.large
        anchors.bottomMargin: Theme.spacing.small

        visible: !root.carousel && !root.tweaking
        height: Math.max(root.rowHeight, Math.min(root.results.length, root.rows) * root.rowHeight)
        clip: true
        verticalLayoutDirection: ListView.BottomToTop
        currentIndex: root.selected
        highlightMoveDuration: Theme.anim.durations.small
        model: root.carousel ? [] : root.results

        highlight: Rectangle {
            radius: Theme.rounding.normal
            color: Theme.layer(3)
        }

        delegate: Item {
            id: row

            required property int index
            required property var modelData

            width: list.width
            height: root.rowHeight

            StateLayer {
                radius: Theme.rounding.normal
                onEntered: root.selected = row.index
                onClicked: {
                    root.selected = row.index;
                    root.launch();
                }
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Theme.padding.normal
                anchors.rightMargin: Theme.padding.normal
                spacing: Theme.spacing.normal

                IconImage {
                    visible: row.modelData.app !== undefined
                    implicitSize: Math.round(Theme.iconSize * 1.5)
                    source: row.modelData.app !== undefined ? Quickshell.iconPath(row.modelData.app, "application-x-executable") : ""
                }

                ClippingRectangle {
                    visible: row.modelData.image !== undefined
                    implicitHeight: root.rowHeight - 2 * Theme.padding.small
                    implicitWidth: Math.round(implicitHeight * 16 / 9)
                    radius: Theme.rounding.small
                    color: row.modelData.colors ? row.modelData.colors.surface : Theme.layer(2)

                    Image {
                        anchors.fill: parent
                        fillMode: Image.PreserveAspectCrop
                        asynchronous: true
                        source: row.modelData.image ? "file://" + row.modelData.image : ""
                        sourceSize.height: parent.height
                    }
                }

                Glyph {
                    visible: row.modelData.icon !== undefined
                    Layout.preferredWidth: Math.round(Theme.iconSize * 1.5)
                    text: row.modelData.icon ?? ""
                    color: row.modelData.icon === Icons.warning ? Theme.c.warning : Theme.c.on_surface_dim
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0

                    StyledText {
                        Layout.fillWidth: true
                        text: row.modelData.title
                    }

                    StyledText {
                        Layout.fillWidth: true
                        visible: text.length > 0
                        text: row.modelData.subtitle ?? ""
                        color: Theme.c.on_surface_dim
                        font.pixelSize: Theme.fontSizes.small
                    }
                }

                Swatches {
                    visible: row.modelData.colors !== undefined
                    colors: row.modelData.colors ?? null
                }

                Glyph {
                    visible: row.modelData.current === true
                    text: Icons.check
                    color: Theme.c.primary
                }
            }
        }

        StyledText {
            anchors.centerIn: parent
            visible: root.results.length === 0
            text: commands.expression !== "" || !root.command ? "Nothing matches" : "Nothing to show"
            color: Theme.c.on_surface_dim
        }
    }

    // One wallpaper row as a picture, for the strip and the grid.
    component WallpaperCard: ClippingRectangle {
        id: card

        required property int index
        required property var modelData

        readonly property bool selected: root.selected === card.index
        // The selected card's scale; the grid's neighbours sit closer.
        property real lift: 1.12

        height: Math.round(card.width * 9 / 16)
        scale: card.selected ? card.lift : 0.92
        radius: Theme.rounding.normal
        color: Theme.layer(2)
        border.width: card.modelData.current ? Math.max(2, Theme.border) : 0
        border.color: Theme.c.primary

        Behavior on scale {
            Anim {}
        }

        Image {
            anchors.fill: parent
            anchors.margins: card.border.width
            visible: card.modelData.image !== undefined
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
            source: card.modelData.image ? "file://" + card.modelData.image : ""
            sourceSize.width: card.width
        }

        Glyph {
            anchors.centerIn: parent
            visible: card.modelData.icon !== undefined
            text: card.modelData.icon ?? ""
            font.pixelSize: Theme.iconSize * 2
            color: Theme.c.on_surface_dim
        }

        // Among the closest to the scheme (Commands.qml).
        Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.margins: Theme.padding.small
            visible: card.modelData.fits === true
            width: badge.implicitWidth + Theme.padding.small * 2
            height: width
            radius: width / 2
            color: Theme.fade(Theme.c.base, 0.75)

            Glyph {
                id: badge

                anchors.centerIn: parent
                text: Icons.palette
                color: Theme.c.primary
                font.pixelSize: Theme.iconSize
            }
        }

        // The name is only legible over an arbitrary photograph if it
        // carries its own ground.
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: label.implicitHeight + Theme.padding.small
            visible: card.selected
            color: Theme.fade(Theme.c.base, 0.75)

            StyledText {
                id: label

                anchors.left: parent.left
                anchors.right: dots.left
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: Theme.padding.normal
                anchors.rightMargin: Theme.spacing.small
                text: card.modelData.title
                elide: Text.ElideRight
                font.pixelSize: Theme.fontSizes.small
            }

            Row {
                id: dots

                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.rightMargin: Theme.padding.normal
                spacing: Theme.padding.small

                Repeater {
                    model: card.modelData.palette ?? []

                    delegate: Rectangle {
                        required property string modelData

                        width: Math.round(Theme.fontSize * 0.8)
                        height: width
                        radius: width / 2
                        color: modelData
                        border.width: 1
                        border.color: Theme.fade(Theme.c.on_surface, 0.3)
                    }
                }
            }
        }

        StateLayer {
            onEntered: root.selected = card.index
            onClicked: {
                root.selected = card.index;
                root.launch();
            }
        }
    }

    // `>wallpaper`: the same rows, as a strip of pictures with the selected
    // one centred; Up opens them as a grid.
    ListView {
        id: wallpapers

        readonly property int cardWidth: Math.round(width / 3)

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Theme.padding.large
        anchors.bottomMargin: Theme.spacing.small

        visible: root.carousel && !root.grid
        height: Math.round(wallpapers.cardWidth * 9 / 16 * 1.15)
        orientation: ListView.Horizontal
        clip: true
        // Room for the selected card's scale.
        spacing: Math.round(wallpapers.cardWidth * 0.12)
        currentIndex: root.selected
        highlightMoveDuration: Theme.anim.durations.normal
        highlightRangeMode: ListView.StrictlyEnforceRange
        preferredHighlightBegin: (wallpapers.width - wallpapers.cardWidth) / 2
        preferredHighlightEnd: (wallpapers.width + wallpapers.cardWidth) / 2
        model: root.carousel && !root.grid ? root.results : []

        delegate: WallpaperCard {
            anchors.verticalCenter: parent?.verticalCenter
            width: wallpapers.cardWidth
        }

        StyledText {
            anchors.centerIn: parent
            visible: root.results.length === 0
            text: Themes.wallpapers.length === 0 ? "No wallpaper installed" : "Nothing matches"
            color: Theme.c.on_surface_dim
        }
    }

    // `>wallpaper`, all at once: `columns` across, scrolling by rows, the
    // closest fits to the scheme first. Down past the last row goes back to
    // the strip.
    GridView {
        id: gallery

        readonly property int columns: 5
        readonly property int gap: Theme.spacing.normal

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Theme.padding.large
        anchors.bottomMargin: Theme.spacing.small

        visible: root.carousel && root.grid
        cellWidth: Math.floor(gallery.width / gallery.columns)
        cellHeight: Math.round((gallery.cellWidth - gallery.gap) * 9 / 16) + gallery.gap
        height: gallery.cellHeight * 4
        clip: true
        currentIndex: root.selected
        highlightMoveDuration: Theme.anim.durations.normal
        highlightRangeMode: GridView.ApplyRange
        preferredHighlightBegin: 0
        preferredHighlightEnd: gallery.height
        model: root.carousel && root.grid ? root.results : []

        delegate: Item {
            id: cell

            required property int index
            required property var modelData

            width: gallery.cellWidth
            height: gallery.cellHeight

            WallpaperCard {
                anchors.centerIn: parent
                width: gallery.cellWidth - gallery.gap
                index: cell.index
                modelData: cell.modelData
                lift: 1.06
            }
        }

        StyledText {
            anchors.centerIn: parent
            visible: root.results.length === 0
            text: Themes.wallpapers.length === 0 ? "No wallpaper installed" : "Nothing matches"
            color: Theme.c.on_surface_dim
        }
    }

    TweakPanel {
        id: panel

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Theme.padding.large
        anchors.bottomMargin: Theme.spacing.small

        visible: root.tweaking
        height: panel.implicitHeight
        needle: commands.needle
    }

    // What the CLI is doing with the last command, or why it failed.
    RowLayout {
        id: status

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: search.top
        anchors.leftMargin: Theme.padding.large + Theme.padding.normal
        anchors.rightMargin: Theme.padding.large + Theme.padding.normal
        anchors.bottomMargin: Theme.spacing.small

        visible: root.command && (Themes.error !== "" || Themes.busy)
        spacing: Theme.spacing.small

        Glyph {
            text: Themes.error !== "" ? Icons.warning : Icons.refresh
            color: Themes.error !== "" ? Theme.c.error : Theme.c.on_surface_dim
            font.pixelSize: Theme.fontSizes.larger
        }

        StyledText {
            Layout.fillWidth: true
            text: Themes.error !== "" ? Themes.error : "applying…"
            color: Themes.error !== "" ? Theme.c.error : Theme.c.on_surface_dim
            font.pixelSize: Theme.fontSizes.small
        }
    }

    Rectangle {
        id: search

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Theme.padding.large

        height: Theme.iconSize + 2 * Theme.padding.normal
        radius: Theme.rounding.full
        color: Theme.layer(2)

        Glyph {
            id: magnifier

            anchors.left: parent.left
            anchors.leftMargin: Theme.padding.larger
            anchors.verticalCenter: parent.verticalCenter
            text: root.command ? Icons.forward : Icons.search
            color: Theme.c.on_surface_dim
        }

        TextInput {
            id: query

            anchors.left: magnifier.right
            anchors.leftMargin: Theme.spacing.small
            anchors.right: parent.right
            anchors.rightMargin: Theme.padding.larger
            anchors.verticalCenter: parent.verticalCenter

            color: Theme.c.on_surface
            selectionColor: Theme.c.primary
            selectedTextColor: Theme.c.on_primary
            font.family: Theme.fontMono
            font.pixelSize: Theme.fontSizes.larger
            focus: true
            selectByMouse: true

            onTextChanged: root.pick()

            // The list grows upwards, so up is the next result; the
            // wallpaper strip runs left to right, and Up opens it as a grid.
            // The tweak panel reads downwards, and Left and Right change
            // its values.
            Keys.onEscapePressed: Ui.closeAll()
            Keys.onReturnPressed: root.tweaking ? panel.commit() : root.launch()
            Keys.onEnterPressed: root.tweaking ? panel.commit() : root.launch()
            Keys.onUpPressed: {
                if (root.tweaking)
                    panel.move(-1);
                else if (root.carousel && root.grid)
                    root.step(-1);
                else if (root.carousel)
                    root.grid = true;
                else
                    root.move(1);
            }
            Keys.onDownPressed: {
                if (root.tweaking)
                    panel.move(1);
                else if (root.carousel && root.grid)
                    root.step(1);
                else
                    root.move(-1);
            }
            Keys.onTabPressed: root.tweaking ? panel.move(1) : root.move(1)
            Keys.onBacktabPressed: root.tweaking ? panel.move(-1) : root.move(-1)
            Keys.onDeletePressed: event => {
                if (root.tweaking)
                    panel.reset();
                else if (root.results[root.selected]?.remove)
                    root.results[root.selected].remove();
                else
                    event.accepted = false;
            }
            Keys.onLeftPressed: event => {
                if (root.tweaking)
                    panel.adjust(-1);
                else if (root.carousel)
                    root.move(-1);
                else
                    event.accepted = false;
            }
            Keys.onRightPressed: event => {
                if (root.tweaking)
                    panel.adjust(1);
                else if (root.carousel)
                    root.move(1);
                else
                    event.accepted = false;
            }

            StyledText {
                anchors.fill: parent
                visible: query.text.length === 0
                text: "Search applications, > for commands"
                color: Theme.c.on_surface_dim
                font.pixelSize: query.font.pixelSize
            }
        }
    }
}
