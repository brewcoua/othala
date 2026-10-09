import QtQuick
import QtQuick.Layouts
import qs.lib
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.notifications
import qs.services

SettingsPage {
    id: root

    title: "Notifications"

    // Applications in the history, then those muted without any left there.
    readonly property var apps: {
        const seen = new Set(Notifs.groups.map(group => group.app));
        const extra = Settings.notifications.muted.filter(app => !seen.has(app)).map(app => ({
                    "app": app,
                    "icon": ""
                }));
        return Notifs.groups.concat(extra);
    }

    // Seconds, 1 to 15, and toasts at once, 1 to 8: both as slider stops.
    readonly property int seconds: Math.round(Settings.notifications.timeout / 1000)

    SectionHeader {
        text: "Do not disturb"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.dnd
        title: "Do not disturb"
        subtitle: "Only critical notifications pop up"
        onClicked: Notifs.dnd = !Notifs.dnd

        Switch {
            checked: Notifs.dnd
            onToggled: on => Notifs.dnd = on
        }
    }

    SectionHeader {
        text: "Popups"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.bell
        title: "Timeout"
        subtitle: root.seconds + " s for a normal notification"

        Slider {
            steps: 14
            value: (root.seconds - 1) / 14
            onMoved: value => Settings.notifications.timeout = (1 + Math.round(value * 14)) * 1000
        }
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.bell
        title: "Popups at once"
        subtitle: Settings.notifications.maxPopups + ""

        Slider {
            steps: 7
            value: (Settings.notifications.maxPopups - 1) / 7
            onMoved: value => Settings.notifications.maxPopups = 1 + Math.round(value * 7)
        }
    }

    SectionHeader {
        text: "Applications"
    }

    StyledText {
        visible: root.apps.length === 0
        Layout.leftMargin: Style.padding.normal
        text: "No application has sent a notification yet"
        color: Theme.c.on_surface_dim
    }

    Repeater {
        model: root.apps

        AppRow {
            required property var modelData

            Layout.fillWidth: true
            app: modelData.app
            icon: modelData.icon
            shown: !Settings.notifications.muted.includes(modelData.app)
            onToggled: on => Notifs.setMuted(modelData.app, !on)
        }
    }

    SectionHeader {
        text: "History"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.bell
        title: Notifs.count + (Notifs.count === 1 ? " notification" : " notifications")

        Chip {
            glyph: Icons.clearAll
            text: "Clear all"
            enabled: Notifs.count > 0
            onClicked: Notifs.clear()
        }
    }
}
