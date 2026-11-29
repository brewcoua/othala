// Power: the profile, the battery, when the machine locks, blanks and sleeps
// by itself, and ending the session.

import QtQuick
import QtQuick.Layouts
import Quickshell.Services.UPower
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.power
import qs.services

SettingsPage {
    id: root

    title: "Power"
    tabs: [["mode", Battery.present ? "Mode & battery" : "Mode"], ["idle", "Idle"], ["session", "Session"]]

    readonly property var profiles: [
        {
            "profile": PowerProfile.PowerSaver,
            "icon": Icons.powerSaver,
            "title": "Power saver"
        },
        {
            "profile": PowerProfile.Balanced,
            "icon": Icons.balanced,
            "title": "Balanced"
        },
        {
            "profile": PowerProfile.Performance,
            "icon": Icons.performance,
            "title": "Performance"
        }
    ]

    // The session action waiting for its confirmation, if any.
    property var pending: null

    Component.onCompleted: Desktop.refresh()

    component Action: Chip {
        id: action

        required property var spec

        glyph: spec.icon
        text: spec.title
        onClicked: {
            if (spec.confirm)
                root.pending = spec;
            else
                spec.run();
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "mode"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Power mode"
        }

        Repeater {
            model: root.profiles.filter(p => p.profile !== PowerProfile.Performance || Power.hasPerformance)

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: modelData.icon
                title: modelData.title
                active: modelData.profile === Power.profile
                onClicked: Power.setProfile(modelData.profile)
            }
        }

        SectionHeader {
            visible: Battery.present
            text: "Battery"
        }

        ListItem {
            visible: Battery.present
            Layout.fillWidth: true
            icon: Battery.charging ? Icons.charging : Icons.battery(Battery.percentage)
            title: Math.round(Battery.percentage) + "%"
            subtitle: {
                const time = Battery.timeText();
                if (Battery.full)
                    return "Fully charged";
                if (Battery.charging)
                    return time === "" ? "Charging" : "Charging, " + time + " until full";
                return time === "" ? "On battery" : "On battery, " + time + " left";
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "idle"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Automatic"
        }

        IdleChoice {
            icon: Icons.secure
            title: "Lock the screen"
            key: "idle.lock"
        }

        IdleChoice {
            icon: Icons.display
            title: "Turn the screen off"
            key: "idle.screen_off"
        }

        IdleChoice {
            icon: Icons.suspend
            title: "Suspend"
            key: "idle.suspend"
        }

        SectionHeader {
            text: "Keep awake"
        }

        ListItem {
            Layout.fillWidth: true
            icon: Icons.caffeine
            title: "Keep awake"
            subtitle: "Stop the machine locking, blanking and suspending by itself"
            onClicked: Power.inhibitIdle = !Power.inhibitIdle

            Switch {
                checked: Power.inhibitIdle
                onToggled: on => Power.inhibitIdle = on
            }
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.tab === "session"
        spacing: Style.spacing.normal

        SectionHeader {
            text: "Session"
        }

        Flow {
            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.normal
            spacing: Style.spacing.small
            visible: root.pending === null

            Action {
                spec: ({
                        "icon": Icons.lock,
                        "title": "Lock",
                        "confirm": false,
                        "run": () => Session.lock()
                    })
            }

            Action {
                spec: ({
                        "icon": Icons.suspend,
                        "title": "Suspend",
                        "confirm": false,
                        "run": () => Session.suspend()
                    })
            }

            Action {
                spec: ({
                        "icon": Icons.logout,
                        "title": "Log out",
                        "confirm": true,
                        "run": () => Session.logout()
                    })
            }

            Action {
                spec: ({
                        "icon": Icons.reboot,
                        "title": "Reboot",
                        "confirm": true,
                        "run": () => Session.reboot()
                    })
            }

            Action {
                spec: ({
                        "icon": Icons.power,
                        "title": "Power off",
                        "confirm": true,
                        "run": () => Session.poweroff()
                    })
            }
        }

        ListItem {
            visible: root.pending !== null
            Layout.fillWidth: true
            icon: root.pending?.icon ?? ""
            title: root.pending?.title ?? ""
            subtitle: "Unsaved work in open applications may be lost"

            Chip {
                text: "Cancel"
                onClicked: root.pending = null
            }

            Chip {
                text: "Confirm"
                selected: true
                onClicked: {
                    const spec = root.pending;
                    root.pending = null;
                    spec.run();
                }
            }
        }
    }
}
