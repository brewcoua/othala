// The Schemes tab.
//
// A look names its own scheme in the repository, so choosing one here is an
// override: it writes `scheme` into the [overrides] section of local.toml and
// pins every look to it until it is dropped again. The pane says so, because
// a setting that silently outlives the look it was chosen for is the kind of
// thing one spends an evening hunting.

import QtQuick
import qs.services
import qs.components

Item {
    id: root

    readonly property var pinned: Looks.tweak("scheme")

    // A preview is a colour swap, not a resolve: what a scheme means for a
    // look is the engine's decision and must not be reimplemented here
    // (SPECS.md §4.3). The swap is faithful except for a look that derives
    // its colours from its wallpaper, where matugen has the last word — so
    // that look gets no preview rather than a wrong one.
    function preview(scheme: var): void {
        if (Look.data === null || Look.data.match_wallpaper)
            return;
        const next = JSON.parse(JSON.stringify(Look.data));
        next.scheme = scheme.scheme;
        next.variant = scheme.variant;
        next.colors = scheme.colors;
        const over = Looks.overrides.colors || {};
        for (const role in over)
            next.colors[role] = over[role];
        Look.preview = next;
    }

    Row {
        id: header

        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Look.padding.normal

        StyledText {
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width - reset.width - parent.spacing
            text: root.pinned === undefined ? "Each look uses the scheme it names." : "Every look is pinned to " + root.pinned + "."
            color: Look.c.on_surface_dim
        }

        Chip {
            id: reset

            anchors.verticalCenter: parent.verticalCenter
            visible: root.pinned !== undefined
            text: "Follow the look"
            glyph: Icons.undo
            onClicked: Looks.unset("scheme")
        }
    }

    ListView {
        id: list

        anchors.top: header.bottom
        anchors.topMargin: Look.padding.normal
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        clip: true
        spacing: Look.padding.small
        model: Looks.schemes

        delegate: Rectangle {
            id: row

            required property var modelData

            readonly property bool active: Look.d !== null && Look.d.scheme === row.modelData.scheme

            width: list.width
            height: Math.round(Look.fontSize * 3.6)
            radius: Look.rounding.normal
            color: pointer.containsMouse ? Look.layer(3) : Look.fade(Look.layer(3), 0)

            border.width: row.active ? Math.max(2, Look.border) : 0
            border.color: Look.c.primary

            Behavior on color {
                ColorAnimation {
                    duration: 120
                }
            }

            Column {
                anchors.left: parent.left
                anchors.leftMargin: Look.padding.normal
                anchors.verticalCenter: parent.verticalCenter
                spacing: 0

                StyledText {
                    text: row.modelData.scheme
                    color: Look.c.on_surface
                }

                StyledText {
                    text: row.modelData.variant
                    color: Look.c.on_surface_dim
                    font.pixelSize: Math.round(Look.fontSize * 0.85)
                }
            }

            Swatches {
                anchors.right: parent.right
                anchors.rightMargin: Look.padding.normal
                anchors.verticalCenter: parent.verticalCenter
                colors: row.modelData.colors
                dot: Math.round(Look.fontSize * 1.2)
            }

            MouseArea {
                id: pointer

                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor

                onEntered: root.preview(row.modelData)
                onExited: Look.preview = null
                // As in LookCard: the preview holds until the pointer
                // leaves, so the apply does not flash the old colours.
                onClicked: Looks.set("scheme", row.modelData.scheme)
            }
        }
    }
}
