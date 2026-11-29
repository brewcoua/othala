// The application launcher, and the `>` commands (lib/launcher/Commands.qml).
//
// Rises out of the frame's bottom edge (modules/drawers/Drawers.qml), which
// gives it keyboard focus while it is open. The list is rebuilt on
// every keystroke from DesktopEntries, which is cheap enough at a few
// hundred entries and means a freshly installed application is findable
// immediately. Best match sits nearest the search field, at the bottom.
//
// Applications, Settings pages and commands share one row shape (Commands.qml
// says which fields), so the list, the keys and Enter treat them alike.

import QtQuick
import qs.lib.services
import qs.lib.launcher
import qs.lib.settings
import qs.services
import qs.lib.components

FocusScope {
    id: root

    property bool shown: false
    // Rows visible at once; more scroll.
    readonly property int rows: 7
    readonly property bool command: query.text.startsWith(">")
    readonly property int rowHeight: Style.iconSize * 2 + Style.padding.small

    readonly property var results: root.command ? commands.results : root.search(query.text)
    property int selected: 0

    implicitWidth: Math.round(Theme.fontSize * 44)
    implicitHeight: search.height + list.height + Style.spacing.small + 2 * Style.padding.large

    Behavior on implicitHeight {
        Anim {
            duration: Style.anim.durations.small
        }
    }

    onShownChanged: {
        if (root.shown) {
            query.text = "";
            root.selected = 0;
        }
    }

    // Applications first, best match nearest the field. A Settings page
    // whose title or keyword the query starts is a strong hit and takes the
    // second place, so "wifi" finds Network without pushing the application
    // that matched best off the top; any other page matching follows the
    // applications. Settings are searched from two characters, since one
    // letter would match half the pages.
    function search(text: string): var {
        const apps = Apps.search(text).map(entry => ({
                    "app": entry.icon,
                    "title": entry.name,
                    "subtitle": entry.genericName || entry.comment || "",
                    "run": () => entry.execute()
                }));
        const needle = text.trim().toLowerCase();
        if (needle.length < 2)
            return apps;
        const pages = Pages.search(needle);
        const strong = page => [page.title].concat(page.keywords).some(w => w.toLowerCase().startsWith(needle));
        const rows = page => commands.settingsRow(page);
        return apps.slice(0, 1).concat(pages.filter(strong).map(rows), apps.slice(1), pages.filter(page => !strong(page)).map(rows));
    }

    onResultsChanged: root.selected = Math.min(root.selected, Math.max(0, root.results.length - 1))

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
        anchors.bottom: search.top
        anchors.margins: Style.padding.large
        anchors.bottomMargin: Style.spacing.small

        launcher: root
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

            onTextChanged: root.selected = 0

            // The list grows upwards, so up is the next result.
            Keys.onEscapePressed: Ui.closeAll()
            Keys.onReturnPressed: root.launch()
            Keys.onEnterPressed: root.launch()
            Keys.onUpPressed: root.move(1)
            Keys.onDownPressed: root.move(-1)
            Keys.onTabPressed: root.move(1)
            Keys.onBacktabPressed: root.move(-1)

            StyledText {
                anchors.fill: parent
                visible: query.text.length === 0
                text: "Search applications and settings, > for commands"
                color: Theme.c.on_surface_dim
                font.pixelSize: query.font.pixelSize
            }
        }
    }
}
