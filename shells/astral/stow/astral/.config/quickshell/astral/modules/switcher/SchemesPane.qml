// The Schemes tab.
//
// A theme names its own scheme in the repository, so choosing one here is an
// override: it writes `scheme` into the [overrides] section of local.toml and
// pins every theme to it until it is dropped again. The pane says so, because
// a setting that silently outlives the theme it was chosen for is the kind of
// thing one spends an evening hunting.

import QtQuick
import qs.services
import qs.components

Item {
    id: root

    readonly property var pinned: Themes.tweak("scheme")

    // A preview is a colour swap, not a resolve: what a scheme means for a
    // theme is the engine's decision and must not be reimplemented here
    // (SPECS.md §4.3). The swap is faithful except for a theme that derives
    // its colours from its wallpaper, where matugen has the last word — so
    // that theme gets no preview rather than a wrong one.
    function preview(scheme: var): void {
        if (Theme.data === null || Theme.data.match_wallpaper)
            return;
        const next = JSON.parse(JSON.stringify(Theme.data));
        next.scheme = scheme.scheme;
        next.variant = scheme.variant;
        next.colors = scheme.colors;
        const over = Themes.overrides.colors || {};
        for (const role in over)
            next.colors[role] = over[role];
        Theme.preview = next;
    }

    Row {
        id: header

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Theme.padding.normal

        StyledText {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - reset.width - parent.spacing
            text: root.pinned === undefined ? "Each theme uses the scheme it names." : "Every theme is pinned to " + root.pinned + "."
            color: Theme.c.on_surface_dim
        }

        Chip {
            id: reset

            anchors.verticalCenter: parent.verticalCenter
            visible: root.pinned !== undefined
            text: "Follow the theme"
            glyph: Icons.undo
            onClicked: Themes.unset("scheme")
        }
    }

    ListView {
        id: list

        anchors.top: header.bottom
        anchors.topMargin: Theme.padding.normal
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        clip: true
        spacing: Theme.padding.small
        model: Themes.schemes

        delegate: Rectangle {
            id: row

            required property var modelData

            readonly property bool active: Theme.d !== null && Theme.d.scheme === row.modelData.scheme

            width: list.width
            height: Math.round(Theme.fontSize * 3.6)
            radius: Theme.rounding.normal
            color: pointer.containsMouse ? Theme.layer(3) : Theme.fade(Theme.layer(3), 0)

            border.width: row.active ? Math.max(2, Theme.border) : 0
            border.color: Theme.c.primary

            Behavior on color {
                ColorAnimation {
                    duration: 120
                }
            }

            Column {
                anchors.left: parent.left
                anchors.leftMargin: Theme.padding.normal
                anchors.verticalCenter: parent.verticalCenter
                spacing: 0

                StyledText {
                    text: row.modelData.scheme
                    color: Theme.c.on_surface
                }

                StyledText {
                    text: row.modelData.variant
                    color: Theme.c.on_surface_dim
                    font.pixelSize: Math.round(Theme.fontSize * 0.85)
                }
            }

            Swatches {
                anchors.right: parent.right
                anchors.rightMargin: Theme.padding.normal
                anchors.verticalCenter: parent.verticalCenter
                colors: row.modelData.colors
                dot: Math.round(Theme.fontSize * 1.2)
            }

            MouseArea {
                id: pointer

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor

                onEntered: root.preview(row.modelData)
                onExited: Theme.preview = null
                // As in ThemeCard: the preview holds until the pointer
                // leaves, so the apply does not flash the old colours.
                onClicked: Themes.set("scheme", row.modelData.scheme)
            }
        }
    }
}
