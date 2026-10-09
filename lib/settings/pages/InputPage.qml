// Input: the keyboard, the mouse and, on a laptop, the touchpad. Unset keys
// show the defaults Hyprland is given by config/stow/hypr/.config/hypr/
// conf.d/30-input.lua.

import QtQuick
import QtQuick.Layouts
import Quickshell.Io
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.input
import qs.services

SettingsPage {
    id: root

    title: "Input"
    tabs: [["keyboard", "Keyboard"], ["pointer", root.hasTouchpad ? "Mouse & touchpad" : "Mouse"]]

    property bool hasTouchpad: false

    Component.onCompleted: Desktop.refresh()

    Process {
        command: ["hyprctl", "devices", "-j"]
        running: true

        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    root.hasTouchpad = JSON.parse(text).mice.some(m => m.name.toLowerCase().includes("touchpad"));
                } catch (e) {
                    console.warn("Input: hyprctl devices: " + e);
                }
            }
        }
    }

    KeyboardSection {
        visible: root.tab === "keyboard"
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "pointer"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Mouse"

            Chip {
                text: "Reset"
                onClicked: Desktop.unset(["input.sensitivity", "input.accel_profile", "input.natural_scroll"])
            }
        }

        SliderRow {
            icon: Icons.tune
            title: "Pointer speed"
            from: -1
            to: 1
            step: 0.05
            value: Desktop.get("input.sensitivity", 0)
            format: v => v.toFixed(2)
            onCommitted: v => Desktop.set({
                    "input.sensitivity": v
                })
        }

        ListItem {
            Layout.fillWidth: true
            icon: Icons.tune
            title: "Acceleration"
            subtitle: "Flat follows the hand exactly, adaptive speeds up with a fast flick"

            Repeater {
                model: ["flat", "adaptive"]

                Chip {
                    required property string modelData

                    text: modelData === "flat" ? "Flat" : "Adaptive"
                    selected: modelData === Desktop.get("input.accel_profile", "adaptive")
                    onClicked: Desktop.set({
                        "input.accel_profile": modelData
                    })
                }
            }
        }

        ListItem {
            Layout.fillWidth: true
            icon: Icons.swap
            title: "Natural scrolling"
            subtitle: "Content follows the wheel"
            onClicked: Desktop.set({
                "input.natural_scroll": !Desktop.get("input.natural_scroll", false)
            })

            Switch {
                checked: Desktop.get("input.natural_scroll", false)
                onToggled: on => Desktop.set({
                        "input.natural_scroll": on
                    })
            }
        }

        SectionHeader {
            visible: root.hasTouchpad
            text: "Touchpad"

            Chip {
                text: "Reset"
                onClicked: Desktop.unset(["input.touchpad.tap_to_click", "input.touchpad.natural_scroll", "input.touchpad.disable_while_typing", "input.touchpad.scroll_factor"])
            }
        }

        ListItem {
            visible: root.hasTouchpad
            Layout.fillWidth: true
            icon: Icons.tune
            title: "Tap to click"
            onClicked: Desktop.set({
                "input.touchpad.tap_to_click": !Desktop.get("input.touchpad.tap_to_click", true)
            })

            Switch {
                checked: Desktop.get("input.touchpad.tap_to_click", true)
                onToggled: on => Desktop.set({
                        "input.touchpad.tap_to_click": on
                    })
            }
        }

        ListItem {
            visible: root.hasTouchpad
            Layout.fillWidth: true
            icon: Icons.swap
            title: "Natural scrolling"
            subtitle: "Content follows the fingers"
            onClicked: Desktop.set({
                "input.touchpad.natural_scroll": !Desktop.get("input.touchpad.natural_scroll", false)
            })

            Switch {
                checked: Desktop.get("input.touchpad.natural_scroll", false)
                onToggled: on => Desktop.set({
                        "input.touchpad.natural_scroll": on
                    })
            }
        }

        ListItem {
            visible: root.hasTouchpad
            Layout.fillWidth: true
            icon: Icons.keyboard
            title: "Disable while typing"
            onClicked: Desktop.set({
                "input.touchpad.disable_while_typing": !Desktop.get("input.touchpad.disable_while_typing", true)
            })

            Switch {
                checked: Desktop.get("input.touchpad.disable_while_typing", true)
                onToggled: on => Desktop.set({
                        "input.touchpad.disable_while_typing": on
                    })
            }
        }

        SliderRow {
            visible: root.hasTouchpad
            icon: Icons.tune
            title: "Scroll speed"
            from: 0.1
            to: 2
            step: 0.1
            value: Desktop.get("input.touchpad.scroll_factor", 0.5)
            format: v => v.toFixed(1) + "x"
            onCommitted: v => Desktop.set({
                    "input.touchpad.scroll_factor": v
                })
        }
    }
}
