// Displays: the arrangement and each output's settings, workspaces, the
// brightness of each screen that has one, and night light.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.displays
import qs.services

SettingsPage {
    title: "Displays"

    Component.onCompleted: Brightness.scan()

    DisplaysPanel {}

    SectionHeader {
        visible: Brightness.backlight || Brightness.ddc.length > 0
        text: "Brightness"
    }

    ListItem {
        Layout.fillWidth: true
        visible: Brightness.backlight
        title: "Built-in display"
        icon: Icons.brightness

        Slider {
            width: Math.round(Theme.fontSize * 16)
            icon: Icons.brightness
            value: Brightness.percent / 100
            onMoved: value => Brightness.set(Math.round(value * 100))
        }
    }

    Repeater {
        model: Brightness.ddc

        ListItem {
            required property var modelData

            Layout.fillWidth: true
            title: modelData.name
            icon: Icons.brightness

            Slider {
                width: Math.round(Theme.fontSize * 16)
                icon: Icons.brightness
                value: modelData.percent / 100
                onMoved: value => Brightness.setDisplay(modelData.num, Math.round(value * 100))
            }
        }
    }

    SectionHeader {
        text: "Night light"
    }

    ListItem {
        Layout.fillWidth: true
        title: "Night light"
        subtitle: "Warms the screen colours"
        icon: Icons.nightLight

        Switch {
            checked: NightLight.enabled
            onToggled: on => NightLight.enabled = on
        }
    }

    ListItem {
        Layout.fillWidth: true
        visible: NightLight.enabled
        title: "Temperature"
        subtitle: NightLight.temperature + " K"
        icon: Icons.nightLight

        // 2500 to 6500 K in 250 K stops: each stop is a write of the settings.
        Slider {
            width: Math.round(Theme.fontSize * 16)
            steps: 16
            icon: Icons.nightLight
            value: (NightLight.temperature - 2500) / 4000
            onMoved: value => NightLight.temperature = 2500 + Math.round(value * 16) * 250
        }
    }

    // Identify, and Keep and Revert while an apply waits, on every screen: a
    // screen gone black cannot show the page.
    Variants {
        model: Quickshell.screens

        PanelWindow {
            required property var modelData

            screen: modelData
            visible: card.wanted
            implicitWidth: card.implicitWidth
            implicitHeight: card.implicitHeight
            color: "transparent"
            exclusionMode: ExclusionMode.Ignore
            WlrLayershell.layer: WlrLayer.Overlay
            WlrLayershell.namespace: "othala-displays"

            ScreenCard {
                id: card

                anchors.fill: parent
                output: modelData.name
            }
        }
    }
}
