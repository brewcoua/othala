// A user scheme's colours: the 34 roles as a grid of swatches. Picking one
// offers the scheme's palette and a hex field; either goes to
// `othala scheme set`, which reapplies the scheme when it is in use.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    required property var scheme

    // The CLI's ROLES (src/theme/model.rs), in its order.
    readonly property var roles: ["base", "surface", "surface_alt", "overlay", "on_surface", "on_surface_dim", "primary", "on_primary", "secondary", "on_secondary", "tertiary", "accent", "success", "warning", "error", "on_error", "border", "border_active", "ansi0", "ansi1", "ansi2", "ansi3", "ansi4", "ansi5", "ansi6", "ansi7", "ansi8", "ansi9", "ansi10", "ansi11", "ansi12", "ansi13", "ansi14", "ansi15"]

    property string role: "primary"

    readonly property string hex: hexField.text.trim()
    readonly property bool hexValid: /^#[0-9a-fA-F]{6}$/.test(root.hex)

    function apply(value: string): void {
        Appearance.setSchemeColour(root.scheme.scheme, root.role, value);
    }

    spacing: Style.spacing.small

    GridLayout {
        Layout.fillWidth: true
        columns: Math.max(1, Math.floor(width / (Style.iconSize * 5)))
        columnSpacing: Style.spacing.small
        rowSpacing: Style.spacing.small

        Repeater {
            model: root.roles

            Rectangle {
                id: cell

                required property string modelData

                Layout.fillWidth: true
                implicitHeight: Style.iconSize + 2 * Style.padding.small
                radius: Style.rounding.small
                color: Theme.layer(1)
                border.width: cell.modelData === root.role ? 2 : Theme.border
                border.color: cell.modelData === root.role ? Theme.c.primary : Theme.c.border

                StateLayer {
                    onClicked: {
                        root.role = cell.modelData;
                        hexField.text = root.scheme.colors[cell.modelData] ?? "";
                    }
                }

                Row {
                    anchors.fill: parent
                    anchors.margins: Style.padding.small
                    spacing: Style.spacing.small

                    Rectangle {
                        width: parent.height
                        height: parent.height
                        radius: width / 2
                        color: root.scheme.colors[cell.modelData] ?? "transparent"
                        border.width: 1
                        border.color: Theme.fade(Theme.c.on_surface, 0.4)
                    }

                    StyledText {
                        width: parent.width - parent.height - parent.spacing
                        height: parent.height
                        text: cell.modelData
                        font.pixelSize: Style.fontSizes.small
                    }
                }
            }
        }
    }

    StyledText {
        Layout.leftMargin: Style.padding.normal
        text: root.role
        font.bold: true
    }

    Flow {
        Layout.fillWidth: true
        spacing: Style.spacing.small

        Repeater {
            model: Object.keys(root.scheme.palette)

            Rectangle {
                id: key

                required property string modelData

                width: Style.iconSize
                height: Style.iconSize
                radius: width / 2
                color: root.scheme.palette[key.modelData]
                border.width: 1
                border.color: Theme.fade(Theme.c.on_surface, 0.4)

                StateLayer {
                    id: pick

                    onClicked: root.apply(key.modelData)
                }

                Tooltip {
                    text: key.modelData
                    visible: pick.containsMouse
                }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Style.spacing.small

        TextField {
            id: hexField

            Layout.fillWidth: true
            monospace: true
            placeholder: "#rrggbb"
            onAccepted: if (root.hexValid)
                root.apply(root.hex)
        }

        Chip {
            text: "Set"
            selected: root.hexValid
            enabled: root.hexValid
            onClicked: root.apply(root.hex)
        }
    }
}
