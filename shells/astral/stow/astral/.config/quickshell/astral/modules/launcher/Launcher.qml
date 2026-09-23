// The application launcher.
//
// Exclusive keyboard focus while it is open, so typing goes here and not to
// whatever was focused underneath. The list is rebuilt on every keystroke
// from DesktopEntries, which is cheap enough at a few hundred entries and
// means a freshly installed application is findable immediately.

import QtQuick
import Quickshell
import Quickshell.Wayland
import Quickshell.Widgets
import qs.services
import qs.components

PanelWindow {
    id: root

    readonly property var results: Apps.search(query.text)
    property int selected: 0

    visible: Ui.launcher

    WlrLayershell.namespace: "astral-launcher"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: root.visible ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

    color: "transparent"
    exclusionMode: ExclusionMode.Ignore

    anchors {
        top: true
        bottom: true
        left: true
        right: true
    }

    onVisibleChanged: {
        if (root.visible) {
            query.text = "";
            root.selected = 0;
            query.forceActiveFocus();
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

    // Clicking outside the card dismisses, which is what every overlay on
    // this desktop does.
    MouseArea {
        anchors.fill: parent
        onClicked: Ui.closeAll()
    }

    Rectangle {
        anchors.fill: parent
        color: Look.fade(Look.c.base, 0.45)
    }

    Rectangle {
        id: card

        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.round(parent.height / 6)

        width: Math.min(Math.round(parent.width * 0.5), 720)
        height: header.height + list.height + 3 * Look.pad

        color: Look.fade(Look.c.surface, Look.alpha)
        radius: Look.radius
        border.width: Look.border
        border.color: Look.c.border

        // Swallow clicks so the dismissing MouseArea below does not see them.
        MouseArea {
            anchors.fill: parent
        }

        Item {
            id: header

            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: Look.pad
            height: Math.round(Look.fontSize * 2.6)

            Glyph {
                id: magnifier

                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: Icons.search
                color: Look.c.on_surface_dim
            }

            TextInput {
                id: query

                anchors.left: magnifier.right
                anchors.leftMargin: Look.pad
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter

                color: Look.c.on_surface
                selectionColor: Look.c.primary
                selectedTextColor: Look.c.on_primary
                font.family: Look.fontUi
                font.pixelSize: Math.round(Look.fontSize * 1.3)
                focus: true
                selectByMouse: true

                Keys.onEscapePressed: Ui.closeAll()
                Keys.onReturnPressed: root.launch()
                Keys.onEnterPressed: root.launch()
                Keys.onUpPressed: root.move(-1)
                Keys.onDownPressed: root.move(1)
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

        ListView {
            id: list

            anchors.top: header.bottom
            anchors.topMargin: Look.pad
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: Look.pad

            height: Math.min(list.contentHeight, Math.round(root.height / 2))
            clip: true
            currentIndex: root.selected
            highlightMoveDuration: 120
            model: root.results

            delegate: Rectangle {
                id: row

                required property int index
                required property var modelData

                readonly property bool current: row.index === root.selected

                width: list.width
                height: Math.round(Look.fontSize * 2.8)
                radius: Look.innerRadius()
                color: row.current ? Look.c.overlay : Look.fade(Look.c.overlay, 0)

                Behavior on color {
                    ColorAnimation {
                        duration: 100
                    }
                }

                IconImage {
                    id: icon

                    anchors.left: parent.left
                    anchors.leftMargin: Look.pad
                    anchors.verticalCenter: parent.verticalCenter
                    implicitSize: Math.round(Look.fontSize * 1.8)
                    source: Quickshell.iconPath(row.modelData.icon, true)
                    visible: icon.source !== ""
                }

                Column {
                    anchors.left: icon.visible ? icon.right : parent.left
                    anchors.leftMargin: Look.pad
                    anchors.right: parent.right
                    anchors.rightMargin: Look.pad
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 0

                    StyledText {
                        width: parent.width
                        text: row.modelData.name
                        color: row.current ? Look.c.on_surface : Look.c.on_surface_dim
                    }

                    StyledText {
                        id: subtitle

                        width: parent.width
                        visible: subtitle.text.length > 0
                        text: row.modelData.genericName || row.modelData.comment || ""
                        color: Look.c.on_surface_dim
                        font.pixelSize: Math.round(Look.fontSize * 0.85)
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onEntered: root.selected = row.index
                    onClicked: {
                        root.selected = row.index;
                        root.launch();
                    }
                }
            }
        }

        StyledText {
            anchors.centerIn: list
            visible: root.results.length === 0
            text: "Nothing matches"
            color: Look.c.on_surface_dim
        }
    }
}
