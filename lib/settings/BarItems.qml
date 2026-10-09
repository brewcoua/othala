pragma Singleton

// What the bar can show, by the ids Settings.bar.modules and
// Settings.bar.hidden hold: the bar's modules (Bar.qml's names) and the icons
// inside the status module. `page` is the Settings page id a context menu or
// the page itself opens for the item, "" when it has none. Ids are distinct
// across both lists, so one `hidden` list serves both; a shell ignores ids
// it does not know.

import QtQuick
import qs.lib.components

QtObject {
    readonly property var modules: [
        {
            id: "logo",
            title: "Logo",
            icon: Icons.special,
            page: ""
        },
        {
            id: "workspaces",
            title: "Workspaces",
            icon: Icons.workspaces,
            page: ""
        },
        {
            id: "activeWindow",
            title: "Active window",
            icon: Icons.window,
            page: ""
        },
        {
            id: "mpris",
            title: "Media",
            icon: Icons.media,
            page: ""
        },
        {
            id: "tray",
            title: "Tray",
            icon: Icons.dashboard,
            page: ""
        },
        {
            id: "audio",
            title: "Volume",
            icon: Icons.volumeHigh,
            page: "sound"
        },
        {
            id: "battery",
            title: "Battery",
            icon: Icons.batteryFull,
            page: "power"
        },
        {
            id: "notifications",
            title: "Notifications",
            icon: Icons.bell,
            page: "notifications"
        },
        {
            id: "theme",
            title: "Theme",
            icon: Icons.palette,
            page: "appearance"
        },
        {
            id: "clock",
            title: "Clock",
            icon: Icons.clock,
            page: "datetime"
        },
        {
            id: "power",
            title: "Power menu",
            icon: Icons.power,
            page: ""
        },
        {
            id: "status",
            title: "Status icons",
            icon: Icons.tune,
            page: ""
        },
        {
            id: "spacer",
            title: "Spacer",
            icon: Icons.swap,
            page: ""
        }
    ]

    readonly property var status: [
        {
            id: "status.notifications",
            title: "Notifications",
            icon: Icons.bell,
            page: "notifications"
        },
        {
            id: "status.recording",
            title: "Screen recording",
            icon: Icons.record,
            page: ""
        },
        {
            id: "status.keepAwake",
            title: "Keep awake",
            icon: Icons.caffeine,
            page: "power"
        },
        {
            id: "status.powerProfile",
            title: "Power profile",
            icon: Icons.performance,
            page: "power"
        },
        {
            id: "status.nightLight",
            title: "Night light",
            icon: Icons.nightLight,
            page: "displays"
        },
        {
            id: "status.airplane",
            title: "Airplane mode",
            icon: Icons.airplane,
            page: "network"
        },
        {
            id: "status.gameMode",
            title: "Game mode",
            icon: Icons.gameMode,
            page: ""
        },
        {
            id: "status.vpn",
            title: "VPN",
            icon: Icons.vpn,
            page: "network"
        },
        {
            id: "status.micMuted",
            title: "Microphone muted",
            icon: Icons.micOff,
            page: "sound"
        },
        {
            id: "status.network",
            title: "Network",
            icon: Icons.wifi,
            page: "network"
        },
        {
            id: "status.bluetooth",
            title: "Bluetooth",
            icon: Icons.bluetooth,
            page: "bluetooth"
        },
        {
            id: "status.audio",
            title: "Volume",
            icon: Icons.volumeHigh,
            page: "sound"
        },
        {
            id: "status.battery",
            title: "Battery",
            icon: Icons.batteryFull,
            page: "power"
        }
    ]

    // The entry for an id, from either list; a stub for one nothing here knows.
    function find(id: string): var {
        return modules.concat(status).find(item => item.id === id) ?? {
            "id": id,
            "title": id,
            "icon": Icons.warning,
            "page": ""
        };
    }
}
