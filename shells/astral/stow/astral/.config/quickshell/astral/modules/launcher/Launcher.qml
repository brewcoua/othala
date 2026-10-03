// The application launcher.
//
// Rises out of the frame's bottom edge (modules/drawers/Drawers.qml), which
// gives it exclusive keyboard focus while it is open. The list is rebuilt on
// every keystroke from DesktopEntries, which is cheap enough at a few
// hundred entries and means a freshly installed application is findable
// immediately. Best match sits nearest the search field, at the bottom.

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
    readonly property int rowHeight: Look.iconSize * 2 + Look.padding.small

    readonly property var results: Apps.search(query.text)
    property int selected: 0

    implicitWidth: Math.round(Look.fontSize * 38)
    implicitHeight: search.height + list.height + Look.spacing.small + 2 * Look.padding.large

    Behavior on implicitHeight {
        Anim {
            duration: Look.anim.durations.small
        }
    }

    onShownChanged: {
        if (root.shown) {
            query.text = "";
            root.selected = 0;
        }
    }

    onResultsChanged: root.selected = 0

    function move(delta: int): void {
        const count = root.results.length;
        if (count === 0)
            return;
        root.selected = (root.selected + delta + count) % count;
    }

    function launch(): void {
        const entry = root.results[root.selected];
        if (entry === undefined)
            return;
        Ui.closeAll();
        entry.execute();
    }

    ListView {
        id: list

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: search.top
        anchors.margins: Look.padding.large
        anchors.bottomMargin: Look.spacing.small

        height: Math.max(root.rowHeight, Math.min(root.results.length, root.rows) * root.rowHeight)
        clip: true
        verticalLayoutDirection: ListView.BottomToTop
        currentIndex: root.selected
        highlightMoveDuration: Look.anim.durations.small
        model: root.results

        highlight: Rectangle {
            radius: Look.rounding.normal
            color: Look.layer(3)
        }

        delegate: Item {
            id: row

            required property int index
            required property var modelData

            width: list.width
            height: root.rowHeight

            StateLayer {
                radius: Look.rounding.normal
                onEntered: root.selected = row.index
                onClicked: {
                    root.selected = row.index;
                    root.launch();
                }
            }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: Look.padding.normal
                anchors.rightMargin: Look.padding.normal
                spacing: Look.spacing.normal

                IconImage {
                    implicitSize: Math.round(Look.iconSize * 1.5)
                    source: Quickshell.iconPath(row.modelData.icon, "application-x-executable")
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0

                    StyledText {
                        Layout.fillWidth: true
                        text: row.modelData.name
                    }

                    StyledText {
                        Layout.fillWidth: true
                        visible: text.length > 0
                        text: row.modelData.genericName || row.modelData.comment || ""
                        color: Look.c.on_surface_dim
                        font.pixelSize: Look.fontSizes.small
                    }
                }
            }
        }

        StyledText {
            anchors.centerIn: parent
            visible: root.results.length === 0
            text: "Nothing matches"
            color: Look.c.on_surface_dim
        }
    }

    Rectangle {
        id: search

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: Look.padding.large

        height: Look.iconSize + 2 * Look.padding.normal
        radius: Look.rounding.full
        color: Look.layer(2)

        Glyph {
            id: magnifier

            anchors.left: parent.left
            anchors.leftMargin: Look.padding.larger
            anchors.verticalCenter: parent.verticalCenter
            text: Icons.search
            color: Look.c.on_surface_dim
        }

        TextInput {
            id: query

            anchors.left: magnifier.right
            anchors.leftMargin: Look.spacing.small
            anchors.right: parent.right
            anchors.rightMargin: Look.padding.larger
            anchors.verticalCenter: parent.verticalCenter

            color: Look.c.on_surface
            selectionColor: Look.c.primary
            selectedTextColor: Look.c.on_primary
            font.family: Look.fontUi
            font.pixelSize: Look.fontSizes.larger
            focus: true
            selectByMouse: true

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
                text: "Search applications"
                color: Look.c.on_surface_dim
                font.pixelSize: query.font.pixelSize
            }
        }
    }
}
