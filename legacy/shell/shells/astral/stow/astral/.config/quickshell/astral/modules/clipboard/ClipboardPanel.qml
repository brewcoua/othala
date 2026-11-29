// The clipboard history, opened at the pointer (modules/drawers/Drawers.qml):
// a filter field, the pinned entries, then everything cliphist kept, newest
// first. Picking an entry puts it back on the clipboard and closes; pasting
// it is left to the application's own key, which differs between a
// terminal and everything else.

import QtQuick
import QtQuick.Layouts
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

FocusScope {
    id: root

    property bool shown: false
    // Rows visible at once; more scroll.
    readonly property int visibleRows: 10
    readonly property int rowHeight: Style.iconSize + 2 * Style.padding.small

    // Pins, marked as such, then the history, in one list.
    readonly property var rows: {
        const q = query.text.toLowerCase();
        const matches = text => text.toLowerCase().includes(q);
        const pins = Array.from(Clipboard.pins).map((text, index) => ({
                    "kind": "pin",
                    "text": text,
                    "index": index
                })).filter(row => matches(row.text));
        const entries = Clipboard.entries.filter(e => matches(e.format !== "" ? "image " + e.format : e.text)).map(e => ({
                    "kind": "entry",
                    "entry": e
                }));
        return pins.concat(entries);
    }
    property int selected: -1

    implicitWidth: Math.round(Theme.fontSize * 26)
    implicitHeight: search.height + list.height + Style.spacing.small + 2 * Style.padding.large

    onShownChanged: {
        if (!root.shown)
            return;
        query.text = "";
        clear.confirming = false;
        root.reselect();
    }

    // Set rather than bound: a new model resets the list's own index,
    // which would break a binding, and the pictures arriving is a new model.
    onSelectedChanged: list.currentIndex = root.selected

    onRowsChanged: {
        if (root.selected >= root.rows.length)
            root.reselect();
    }

    function reselect(): void {
        root.selected = root.rows.length > 0 ? 0 : -1;
    }

    function move(delta: int): void {
        const count = root.rows.length;
        if (count > 0)
            root.selected = (root.selected + delta + count) % count;
    }

    function pick(row: var): void {
        if (row === undefined)
            return;
        if (row.kind === "pin")
            Clipboard.copyText(row.text);
        else
            Clipboard.copy(row.entry);
        Ui.closeAll();
    }

    function remove(row: var): void {
        if (row?.kind === "pin")
            Clipboard.unpin(row.index);
        else if (row?.kind === "entry")
            Clipboard.remove(row.entry);
    }

    function togglePin(row: var): void {
        if (row?.kind === "pin")
            Clipboard.unpin(row.index);
        else if (row?.kind === "entry")
            Clipboard.pin(row.entry);
    }

    // A second click within a few seconds clears the history; the pins
    // stay.
    IconButton {
        id: clear

        property bool confirming: false

        anchors.right: parent.right
        anchors.rightMargin: Style.padding.large
        anchors.verticalCenter: search.verticalCenter
        visible: Clipboard.entries.length > 0
        icon: Icons.clearAll
        filled: clear.confirming
        onClicked: {
            if (clear.confirming) {
                clear.confirming = false;
                Clipboard.wipe();
            } else {
                clear.confirming = true;
                disarm.restart();
            }
        }

        Timer {
            id: disarm

            interval: 3000
            onTriggered: clear.confirming = false
        }

        Tooltip {
            text: "Click again to clear the history"
            visible: clear.confirming
            delay: 0
        }
    }

    Rectangle {
        id: search

        anchors.left: parent.left
        anchors.right: clear.visible ? clear.left : parent.right
        anchors.top: parent.top
        anchors.margins: Style.padding.large
        anchors.rightMargin: clear.visible ? Style.spacing.small : Style.padding.large

        height: Style.iconSize + 2 * Style.padding.normal
        radius: Style.rounding.full
        color: Theme.layer(2)

        Glyph {
            id: magnifier

            anchors.left: parent.left
            anchors.leftMargin: Style.padding.larger
            anchors.verticalCenter: parent.verticalCenter
            text: Icons.search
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

            Keys.onEscapePressed: Ui.closeAll()
            Keys.onReturnPressed: root.pick(root.rows[root.selected])
            Keys.onEnterPressed: root.pick(root.rows[root.selected])
            Keys.onUpPressed: root.move(-1)
            Keys.onDownPressed: root.move(1)
            Keys.onTabPressed: root.move(1)
            Keys.onBacktabPressed: root.move(-1)
            Keys.onDeletePressed: root.remove(root.rows[root.selected])
            Keys.onPressed: event => {
                if (event.key === Qt.Key_P && (event.modifiers & Qt.ControlModifier)) {
                    root.togglePin(root.rows[root.selected]);
                    event.accepted = true;
                }
            }

            StyledText {
                anchors.fill: parent
                visible: query.text.length === 0
                text: "Search the clipboard"
                color: Theme.c.on_surface_dim
                font.pixelSize: query.font.pixelSize
            }
        }
    }

    ListView {
        id: list

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: search.bottom
        anchors.margins: Style.padding.large
        anchors.topMargin: Style.spacing.small

        height: Math.max(root.rowHeight, Math.min(list.contentHeight, root.visibleRows * root.rowHeight))
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        highlightMoveDuration: Style.anim.durations.small
        model: root.rows

        onModelChanged: list.currentIndex = root.selected

        highlight: Rectangle {
            radius: Style.rounding.normal
            color: Theme.layer(3)
        }

        delegate: Item {
            id: row

            required property int index
            required property var modelData

            readonly property bool picture: row.modelData.kind === "entry" && row.modelData.entry.format !== ""

            width: list.width
            height: row.picture ? root.rowHeight * 3 : root.rowHeight

            StateLayer {
                radius: Style.rounding.normal
                onEntered: root.selected = row.index
                onClicked: root.pick(row.modelData)
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Style.padding.normal
                anchors.rightMargin: Style.padding.small
                spacing: Style.spacing.small

                Glyph {
                    visible: row.modelData.kind === "pin"
                    text: Icons.pin
                    fill: 1
                    color: Theme.c.primary
                    font.pixelSize: Style.iconSizes.small
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: !row.picture
                    text: (row.modelData.kind === "pin" ? row.modelData.text : row.modelData.entry?.text ?? "").replace(/\s+/g, " ").trim()
                    elide: Text.ElideRight
                    maximumLineCount: 1
                }

                ClippingRectangle {
                    visible: row.picture
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.topMargin: Style.padding.small
                    Layout.bottomMargin: Style.padding.small
                    radius: Style.rounding.small
                    color: Theme.layer(2)

                    Image {
                        anchors.fill: parent
                        fillMode: Image.PreserveAspectFit
                        asynchronous: true
                        source: row.picture && row.modelData.entry.image !== "" ? "file://" + row.modelData.entry.image : ""
                        sourceSize.height: parent.height
                    }

                    StyledText {
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.margins: Style.padding.small
                        text: row.picture ? row.modelData.entry.format + " · " + row.modelData.entry.size : ""
                        color: Theme.c.on_surface_dim
                        font.pixelSize: Style.fontSizes.small
                    }
                }

                // Shown on the selected row only, so the text has the width
                // the rest of the time.
                IconButton {
                    visible: root.selected === row.index && !row.picture
                    icon: row.modelData.kind === "pin" ? Icons.unpin : Icons.pin
                    onClicked: root.togglePin(row.modelData)
                }

                IconButton {
                    visible: root.selected === row.index
                    icon: Icons.forget
                    onClicked: root.remove(row.modelData)
                }
            }
        }

        StyledText {
            anchors.centerIn: parent
            visible: root.rows.length === 0
            text: query.text !== "" ? "Nothing matches" : "Nothing copied yet"
            color: Theme.c.on_surface_dim
        }
    }
}
