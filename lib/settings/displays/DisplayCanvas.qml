// The arrangement: every placed output as a tile to drag, the outline of
// where it will land, and the pointer's snap. Edits go to the panel.

import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import qs.lib.services
import qs.services
import qs.lib.components

Rectangle {
    id: canvas

    required property var panel

    // Frozen while dragging, so the scale does not shift
    // under the pointer as the bounds grow.
    property bool dragging: false
    // Where the dragged output will land, in canvas pixels.
    property rect ghost: Qt.rect(0, 0, 0, 0)
    property rect frozen: Qt.rect(0, 0, 1, 1)
    readonly property rect live: {
        const rs = panel.placed.map(panel.rect);
        if (rs.length === 0)
            return Qt.rect(0, 0, 1920, 1080);
        const x0 = Math.min(...rs.map(r => r.x)), y0 = Math.min(...rs.map(r => r.y));
        const x1 = Math.max(...rs.map(r => r.x + r.width)), y1 = Math.max(...rs.map(r => r.y + r.height));
        return Qt.rect(x0, y0, x1 - x0, y1 - y0);
    }
    readonly property rect bounds: canvas.dragging ? canvas.frozen : canvas.live
    readonly property real pad: Style.padding.large * 2
    readonly property real fit: Math.min((canvas.width - 2 * canvas.pad) / canvas.bounds.width, (canvas.height - 2 * canvas.pad) / canvas.bounds.height)
    // Centres the layout in the canvas.
    readonly property point origin: Qt.point((canvas.width - canvas.bounds.width * canvas.fit) / 2, (canvas.height - canvas.bounds.height * canvas.fit) / 2)

    Layout.fillWidth: true
    // Fixed: the page scrolls, so a height following the width would grow
    // with it.
    Layout.preferredHeight: Math.round(Theme.fontSize * 22)
    radius: Style.rounding.normal
    color: Theme.layer(1)

    Repeater {
        model: panel.placed

        Rectangle {
            id: tile

            required property var modelData
            readonly property rect r: panel.rect(tile.modelData)
            // The pointer's offset while dragging, in canvas pixels,
            // and where the output would land from there.
            property point drag: Qt.point(0, 0)
            property point landing: Qt.point(0, 0)
            readonly property bool chosen: tile.modelData.name === panel.selected

            x: canvas.origin.x + (tile.r.x - canvas.bounds.x) * canvas.fit + tile.drag.x
            y: canvas.origin.y + (tile.r.y - canvas.bounds.y) * canvas.fit + tile.drag.y
            z: handler.active ? 1 : 0
            width: tile.r.width * canvas.fit - 2
            height: tile.r.height * canvas.fit - 2
            radius: Style.rounding.small
            color: tile.chosen ? Theme.fade(Theme.c.primary, 0.3) : Theme.layer(3)
            border.width: tile.chosen ? 2 : Theme.border
            border.color: tile.chosen ? Theme.c.primary : Theme.c.border

            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 2 * Style.padding.small
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: tile.modelData.name
                    font.bold: true
                    elide: Text.ElideRight
                }

                StyledText {
                    Layout.fillWidth: true
                    horizontalAlignment: Text.AlignHCenter
                    text: [tile.modelData.mode.replace(/@.*/, "")].concat(tile.modelData.name === Theme.primaryScreen?.name ? ["primary"] : [], tile.modelData.name === panel.host ? ["here"] : []).join(" · ")
                    font.pixelSize: Style.fontSizes.small
                    color: Theme.c.on_surface_dim
                    elide: Text.ElideRight
                }
            }

            TapHandler {
                onTapped: panel.selected = tile.modelData.name
            }

            DragHandler {
                id: handler

                target: null
                onActiveChanged: {
                    if (handler.active) {
                        tile.landing = Qt.point(tile.modelData.x, tile.modelData.y);
                        canvas.ghost = Qt.rect(tile.x, tile.y, tile.width, tile.height);
                        canvas.frozen = canvas.live;
                        canvas.dragging = true;
                        panel.selected = tile.modelData.name;
                        return;
                    }
                    const to = tile.landing;
                    tile.drag = Qt.point(0, 0);
                    canvas.dragging = false;
                    if (to.x !== tile.modelData.x || to.y !== tile.modelData.y)
                        panel.edit(tile.modelData.name, {
                            "x": to.x,
                            "y": to.y
                        });
                }
                // Snapped as it moves, so the tile shows where it will land.
                // The tile follows the pointer, and jumps onto its
                // landing spot only when the pointer is close to it.
                onTranslationChanged: {
                    if (!handler.active)
                        return;
                    const f = canvas.fit, near = 24;
                    const raw = Qt.point(tile.r.x + handler.translation.x / f, tile.r.y + handler.translation.y / f);
                    tile.landing = panel.settle(tile.modelData.name, raw.x, raw.y, near / f);
                    const close = Math.hypot(tile.landing.x - raw.x, tile.landing.y - raw.y) * f < near;
                    const shown = close ? tile.landing : raw;
                    tile.drag = Qt.point((shown.x - tile.r.x) * f, (shown.y - tile.r.y) * f);
                    canvas.ghost = Qt.rect(canvas.origin.x + (tile.landing.x - canvas.bounds.x) * f, canvas.origin.y + (tile.landing.y - canvas.bounds.y) * f, tile.width, tile.height);
                }
            }
        }
    }

    Shape {
        x: canvas.ghost.x
        y: canvas.ghost.y
        width: canvas.ghost.width
        height: canvas.ghost.height
        visible: canvas.dragging
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: Theme.c.primary
            strokeWidth: 2
            strokeStyle: ShapePath.DashLine
            dashPattern: [4, 3]
            fillColor: "transparent"

            PathRectangle {
                width: canvas.ghost.width
                height: canvas.ghost.height
                radius: Style.rounding.small
            }
        }
    }

    StyledText {
        anchors.left: parent.left
        anchors.bottom: parent.bottom
        anchors.margins: Style.padding.normal
        text: "Drag to arrange; the outline shows where it will land."
        font.pixelSize: Style.fontSizes.small
        color: Theme.c.on_surface_dim
    }
}
