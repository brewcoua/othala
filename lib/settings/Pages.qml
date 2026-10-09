pragma Singleton

// The Settings app's pages, in the order the sidebar lists them under the
// headings in `groups`. Each `source` is a file under pages/, relative to
// this one. The sidebar, the launcher's settings search and the bar's context
// menu all read this list, so a page exists in all three by being named here.

import QtQuick
import qs.lib
import qs.lib.components

QtObject {
    id: root

    readonly property var groups: ["Connections", "Devices", "Personalisation", "System"]

    readonly property var list: [
        {
            id: "network",
            group: "Connections",
            title: "Network",
            icon: Icons.wifi,
            keywords: ["wifi", "wi-fi", "wireless", "ethernet", "vpn", "internet", "hotspot"],
            source: "pages/NetworkPage.qml"
        },
        {
            id: "bluetooth",
            group: "Connections",
            title: "Bluetooth",
            icon: Icons.bluetooth,
            keywords: ["pair", "devices", "headphones", "wireless"],
            source: "pages/BluetoothPage.qml"
        },
        {
            id: "sound",
            group: "Devices",
            title: "Sound",
            icon: Icons.headphones,
            keywords: ["audio", "volume", "speakers", "microphone", "output", "input"],
            source: "pages/SoundPage.qml"
        },
        {
            id: "displays",
            group: "Devices",
            title: "Displays",
            icon: Icons.display,
            keywords: ["monitor", "screen", "resolution", "scale", "refresh", "rotation", "mirror", "night light"],
            source: "pages/DisplaysPage.qml"
        },
        {
            id: "input",
            group: "Devices",
            title: "Input",
            icon: Icons.keyboard,
            keywords: ["keyboard", "layout", "mouse", "touchpad", "trackpad", "scroll", "repeat", "tap", "sensitivity"],
            source: "pages/InputPage.qml"
        },
        {
            id: "power",
            group: "Devices",
            title: "Power",
            icon: Icons.balanced,
            keywords: ["battery", "profile", "performance", "idle", "lock", "suspend", "sleep", "screen off", "timeout"],
            source: "pages/PowerPage.qml"
        },
        {
            id: "appearance",
            group: "Personalisation",
            title: "Appearance",
            icon: Icons.palette,
            keywords: ["theme", "preset", "scheme", "colours", "colors", "wallpaper", "font", "dark", "light", "shape", "rounding"],
            source: "pages/AppearancePage.qml"
        },
        {
            id: "bar",
            group: "Personalisation",
            title: "Bar & icons",
            icon: Icons.dashboard,
            keywords: ["panel", "edge", "position", "modules", "hide", "tray", "density", "clock"],
            source: "pages/BarPage.qml"
        },
        {
            id: "notifications",
            group: "Personalisation",
            title: "Notifications",
            icon: Icons.bell,
            keywords: ["toast", "popup", "do not disturb", "dnd", "timeout"],
            source: "pages/NotificationsPage.qml"
        },
        {
            id: "datetime",
            group: "System",
            title: "Date & time",
            icon: Icons.clock,
            keywords: ["clock", "timezone", "time zone", "ntp", "24-hour", "24h"],
            source: "pages/DateTimePage.qml"
        },
        {
            id: "apps",
            group: "System",
            title: "Default apps",
            icon: Icons.window,
            keywords: ["browser", "terminal", "mail", "file manager", "mime", "open with", "associations"],
            source: "pages/AppsPage.qml"
        },
        {
            id: "about",
            group: "System",
            title: "About & updates",
            icon: Icons.info,
            keywords: ["version", "system", "hardware", "update", "upgrade", "os", "kernel"],
            source: "pages/AboutPage.qml"
        }
    ]

    // The page with this id, or undefined. `id` may name a tab of it too,
    // as in "appearance/wallpaper" (SettingsPage.qml).
    function find(id: string): var {
        const page = id.split("/")[0];
        return root.list.find(entry => entry.id === page);
    }

    // The pages whose title or keywords hold every word of `text`; all of
    // them for an empty one.
    function search(text: string): var {
        const needle = text.trim().toLowerCase();
        if (needle === "")
            return root.list;
        return root.list.filter(page => Util.matches(page.title + " " + page.keywords.join(" "), needle));
    }
}
