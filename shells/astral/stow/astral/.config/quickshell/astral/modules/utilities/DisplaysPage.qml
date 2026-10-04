// Displays: mode, scale, rotation and whether each monitor is on. "Apply"
// changes Hyprland now; "Save" keeps what Hyprland is running across reloads
// (`othala display save`); arranging monitors by dragging them is left to
// nwg-displays, behind "Advanced".

import QtQuick
import QtQuick.Layouts
import qs.services
import qs.components

Flickable {
    id: root

    implicitHeight: content.implicitHeight
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    // One control: a value between two arrows.
    component Stepper: RowLayout {
        id: stepper

        property string label: ""
        property string value: ""

        signal step(int delta)

        spacing: Theme.spacing.small

        StyledText {
            Layout.fillWidth: true
            text: stepper.label
            color: Theme.c.on_surface_dim
        }

        IconButton {
            icon: Icons.remove
            onClicked: stepper.step(-1)
        }

        StyledText {
            Layout.minimumWidth: Math.round(Theme.fontSize * 8)
            horizontalAlignment: Text.AlignHCenter
            text: stepper.value
        }

        IconButton {
            icon: Icons.add
            onClicked: stepper.step(1)
        }
    }

    ColumnLayout {
        id: content

        width: root.width
        spacing: Theme.spacing.normal

        StyledText {
            Layout.fillWidth: true
            visible: Monitors.error !== ""
            text: Monitors.error
            color: Theme.c.error
            wrapMode: Text.Wrap
        }

        Repeater {
            model: Monitors.list

            Rectangle {
                id: card

                required property var modelData

                // What will be applied: starts as what is running.
                readonly property var modes: [...new Set(card.modelData.availableModes.map(m => m.replace(/Hz$/, "")))]
                property string mode: Monitors.mode(card.modelData)
                property real factor: card.modelData.scale
                property int quarters: card.modelData.transform
                property bool disabled: card.modelData.disabled

                Layout.fillWidth: true
                implicitHeight: fields.implicitHeight + 2 * Theme.padding.large
                radius: Theme.rounding.normal
                color: Theme.layer(1)

                ColumnLayout {
                    id: fields

                    anchors.fill: parent
                    anchors.margins: Theme.padding.large
                    spacing: Theme.spacing.small

                    RowLayout {
                        spacing: Theme.spacing.normal

                        Glyph {
                            text: Icons.display
                            fill: card.disabled ? 0 : 1
                            color: card.disabled ? Theme.c.on_surface_dim : Theme.c.primary
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 0

                            StyledText {
                                Layout.fillWidth: true
                                text: card.modelData.name
                                font.bold: true
                            }

                            StyledText {
                                Layout.fillWidth: true
                                text: card.modelData.description
                                font.pixelSize: Theme.fontSizes.small
                                color: Theme.c.on_surface_dim
                            }
                        }

                        Switch {
                            checked: !card.disabled
                            onToggled: on => card.disabled = !on
                        }
                    }

                    Stepper {
                        Layout.fillWidth: true
                        visible: !card.disabled
                        label: "Mode"
                        value: card.mode.replace(/\.\d+$/, "") + " Hz"
                        onStep: delta => {
                            const i = card.modes.indexOf(card.mode);
                            card.mode = card.modes[Math.max(0, Math.min(card.modes.length - 1, (i < 0 ? 0 : i) + delta))];
                        }
                    }

                    Stepper {
                        Layout.fillWidth: true
                        visible: !card.disabled
                        label: "Scale"
                        value: card.factor.toFixed(2)
                        onStep: delta => card.factor = Math.max(0.5, Math.min(3, card.factor + delta * 0.25))
                    }

                    Stepper {
                        Layout.fillWidth: true
                        visible: !card.disabled
                        label: "Rotation"
                        value: (card.quarters % 4) * 90 + "°"
                        onStep: delta => card.quarters = (card.quarters + delta + 4) % 4
                    }

                    StyledText {
                        Layout.fillWidth: true
                        visible: !card.disabled
                        text: "Position " + card.modelData.x + ", " + card.modelData.y
                        font.pixelSize: Theme.fontSizes.small
                        color: Theme.c.on_surface_dim
                    }

                    Chip {
                        Layout.alignment: Qt.AlignRight
                        text: "Apply"
                        selected: true
                        onClicked: Monitors.apply(card.modelData.name, {
                            "mode": card.mode,
                            "x": card.modelData.x,
                            "y": card.modelData.y,
                            "scale": card.factor,
                            "transform": card.quarters,
                            "disabled": card.disabled
                        })
                    }
                }
            }
        }

        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: Theme.spacing.small

            Chip {
                glyph: Icons.external
                text: "Advanced"
                onClicked: {
                    Ui.closeAll();
                    Monitors.advanced();
                }
            }

            Chip {
                glyph: Icons.save
                text: "Save"
                onClicked: Monitors.save()
            }
        }
    }
}
