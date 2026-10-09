// The application launcher, and the `>` commands (lib/launcher/Commands.qml).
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
import qs.lib
import qs.lib.services
import qs.lib.launcher
import qs.services
import qs.lib.components

FocusScope {
    id: root

    property bool shown: false
    // Rows visible at once; more scroll.
    readonly property int rows: 7
    readonly property bool command: query.text.startsWith(">")
    // How the rows of the command showing are drawn (Commands.qml), or ""
    // for applications and the command list.
    readonly property string view: root.command ? commands.view : ""
    readonly property bool carousel: root.view === "strip"
    readonly property bool tweaking: root.view === "panel"
    // `>wallpaper` as a grid rather than a strip; each opening starts as a
    // strip.
    property bool grid: false
    // Themes and presets are told apart by their wallpapers, so their rows
    // are tall enough to show them.
    readonly property bool looks: root.view === "looks"
    readonly property int rowHeight: root.looks ? Style.iconSize * 4 : Style.iconSize * 2 + Style.padding.small

    readonly property var results: root.command ? commands.results : Apps.search(query.text).map(entry => ({
                "app": entry.icon,
                "title": entry.name,
                "subtitle": entry.genericName || entry.comment || "",
                "run": () => entry.execute()
            }))
    property int selected: 0

    readonly property var previewed: {
        if (root.tweaking)
            return root.shown ? tweaks.preview : null;
        const row = root.results[root.selected];
        return root.shown && row !== undefined && row.preview ? row.preview : null;
    }

    implicitWidth: Math.round(Theme.fontSize * (root.carousel ? 80 : root.looks || root.tweaking ? 56 : 44))
    implicitHeight: search.height + (root.carousel ? (root.grid ? gallery.height : wallpapers.height) : root.tweaking ? panel.height : list.height) + (status.visible ? status.height + Style.spacing.small : 0) + Style.spacing.small + 2 * Style.padding.large

    Behavior on implicitWidth {
        Anim {
            duration: Style.anim.durations.small
        }
    }

    Behavior on implicitHeight {
        Anim {
            duration: Style.anim.durations.small
        }
    }

    // Ui.prompt opens on a command, which is how Mod+O lands on `>theme `.
    // Closing drops a tweak draft, as Esc promises.
    onShownChanged: {
        tweaks.clear();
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
        if (root.previewed !== null || !Othala.busy)
            Theme.preview = root.previewed;
    }

    Connections {
        target: Othala

        function onBusyChanged(): void {
            if (!Othala.busy)
                Theme.preview = root.previewed;
        }
    }

    Commands {
        id: commands

        text: query.text
    }

    Tweaks {
        id: tweaks

        needle: commands.needle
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

    // A row's icon is the name of a glyph in Icons.
    function glyph(name: var): string {
        return name === undefined ? "" : Icons[name];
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

    ResultList {
        id: list

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Style.padding.large
        anchors.bottomMargin: Style.spacing.small

        launcher: root
    }

    WallpaperStrip {
        id: wallpapers

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Style.padding.large
        anchors.bottomMargin: Style.spacing.small

        launcher: root
    }

    WallpaperGrid {
        id: gallery

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Style.padding.large
        anchors.bottomMargin: Style.spacing.small

        launcher: root
    }

    TweakPanel {
        id: panel

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: status.visible ? status.top : search.top
        anchors.margins: Style.padding.large
        anchors.bottomMargin: Style.spacing.small

        visible: root.tweaking
        height: panel.implicitHeight
        tweaks: tweaks
    }

    // What the CLI is doing with the last command, or why it failed.
    RowLayout {
        id: status

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: search.top
        anchors.leftMargin: Style.padding.large + Style.padding.normal
        anchors.rightMargin: Style.padding.large + Style.padding.normal
        anchors.bottomMargin: Style.spacing.small

        visible: root.command && (Othala.error !== "" || Othala.busy)
        spacing: Style.spacing.small

        Glyph {
            text: Othala.error !== "" ? Icons.warning : Icons.refresh
            color: Othala.error !== "" ? Theme.c.error : Theme.c.on_surface_dim
            font.pixelSize: Style.fontSizes.larger
        }

        StyledText {
            Layout.fillWidth: true
            text: Othala.error !== "" ? Othala.error : "applying…"
            color: Othala.error !== "" ? Theme.c.error : Theme.c.on_surface_dim
            font.pixelSize: Style.fontSizes.small
        }
    }

    Rectangle {
        id: search

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Style.padding.large

        height: Style.iconSize + 2 * Style.padding.normal
        radius: Style.rounding.full
        color: Theme.layer(2)

        Glyph {
            id: magnifier

            anchors.left: parent.left
            anchors.leftMargin: Style.padding.larger
            anchors.verticalCenter: parent.verticalCenter
            text: root.command ? Icons.forward : Icons.search
            color: Theme.c.on_surface_dim
        }

        TextInput {
            id: query

            anchors.left: magnifier.right
            anchors.leftMargin: Style.spacing.small
            anchors.right: parent.right
            anchors.rightMargin: Style.padding.larger
            anchors.verticalCenter: parent.verticalCenter

            color: Theme.c.on_surface
            selectionColor: Theme.c.primary
            selectedTextColor: Theme.c.on_primary
            font.family: Theme.fontMono
            font.pixelSize: Style.fontSizes.larger
            focus: true
            selectByMouse: true

            onTextChanged: root.pick()

            // The list grows upwards, so up is the next result; the
            // wallpaper strip runs left to right, and Up opens it as a grid.
            // The tweak panel reads downwards, and Left and Right change
            // its values.
            Keys.onEscapePressed: Ui.closeAll()
            Keys.onReturnPressed: root.tweaking ? tweaks.commit() : root.launch()
            Keys.onEnterPressed: root.tweaking ? tweaks.commit() : root.launch()
            Keys.onUpPressed: {
                if (root.tweaking)
                    tweaks.move(-1);
                else if (root.carousel && root.grid)
                    root.step(-1);
                else if (root.carousel)
                    root.grid = true;
                else
                    root.move(1);
            }
            Keys.onDownPressed: {
                if (root.tweaking)
                    tweaks.move(1);
                else if (root.carousel && root.grid)
                    root.step(1);
                else
                    root.move(-1);
            }
            Keys.onTabPressed: root.tweaking ? tweaks.move(1) : root.move(1)
            Keys.onBacktabPressed: root.tweaking ? tweaks.move(-1) : root.move(-1)
            Keys.onDeletePressed: event => {
                if (root.tweaking)
                    tweaks.reset();
                else if (root.results[root.selected]?.remove)
                    root.results[root.selected].remove();
                else
                    event.accepted = false;
            }
            Keys.onLeftPressed: event => {
                if (root.tweaking)
                    tweaks.adjust(-1);
                else if (root.carousel)
                    root.move(-1);
                else
                    event.accepted = false;
            }
            Keys.onRightPressed: event => {
                if (root.tweaking)
                    tweaks.adjust(1);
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
