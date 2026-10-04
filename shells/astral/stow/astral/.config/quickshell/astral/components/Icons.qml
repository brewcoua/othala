pragma Singleton

// Icons, by name: Material Symbols ligatures, drawn by components/Glyph.qml.
//
// A ligature is the icon's name typed in the icon font, which the font itself
// turns into the symbol. Naming one here is not naming a colour, a radius or
// a font, so it does not breach the tracked-configuration rule.

import QtQuick
import Quickshell

QtObject {
    id: root

    readonly property string volumeHigh: "volume_up"
    readonly property string volumeLow: "volume_down"
    readonly property string volumeOff: "volume_off"
    readonly property string micOff: "mic_off"

    readonly property string batteryFull: "battery_full"
    readonly property string batteryThreeQuarters: "battery_5_bar"
    readonly property string batteryHalf: "battery_3_bar"
    readonly property string batteryQuarter: "battery_2_bar"
    readonly property string batteryEmpty: "battery_alert"
    readonly property string charging: "battery_charging_full"

    readonly property string brightness: "brightness_6"
    readonly property string clock: "schedule"
    readonly property string bell: "notifications"
    readonly property string search: "search"
    readonly property string close: "close"
    readonly property string warning: "warning"

    // The switcher.
    readonly property string palette: "palette"
    readonly property string wallpaper: "wallpaper"
    readonly property string colours: "format_paint"
    readonly property string check: "check"
    readonly property string calendar: "calendar_month"
    readonly property string undo: "undo"
    readonly property string refresh: "refresh"

    readonly property string play: "play_arrow"
    readonly property string pause: "pause"
    readonly property string next: "skip_next"
    readonly property string previous: "skip_previous"

    readonly property string download: "arrow_downward"
    readonly property string upload: "arrow_upward"
    readonly property string music: "music_note"

    // The control centre.
    readonly property string wifi: "wifi"
    readonly property string wifiOff: "wifi_off"
    readonly property string wired: "lan"
    readonly property string vpn: "vpn_key"
    readonly property string forget: "delete"
    readonly property string bluetooth: "bluetooth"
    readonly property string bluetoothConnected: "bluetooth_connected"
    readonly property string bluetoothOff: "bluetooth_disabled"
    readonly property string dnd: "do_not_disturb_on"
    readonly property string nightLight: "nightlight"
    readonly property string caffeine: "coffee"
    readonly property string mic: "mic"
    readonly property string headphones: "headphones"
    readonly property string display: "monitor"
    readonly property string tune: "tune"
    readonly property string forward: "chevron_right"
    readonly property string back: "arrow_back"
    readonly property string add: "add"
    readonly property string remove: "remove"
    readonly property string rotate: "rotate_right"
    readonly property string external: "open_in_new"
    readonly property string save: "save"
    readonly property string secure: "lock"
    readonly property string powerSaver: "eco"
    readonly property string balanced: "balance"
    readonly property string performance: "speed"

    readonly property string lock: "lock"
    readonly property string logout: "logout"
    readonly property string suspend: "bedtime"
    readonly property string reboot: "restart_alt"
    readonly property string power: "power_settings_new"

    // The bar's stand-in for an application: no window, the desktop.
    readonly property string desktop: "desktop_windows"
    readonly property string window: "web_asset"
    readonly property string special: "star"

    // A desktop entry's categories as one symbol, first match wins, so the
    // specific categories come before the broad ones they usually sit with.
    readonly property var categoryIcons: [["WebBrowser", "language"], ["TerminalEmulator", "terminal"], ["IDE", "code"], ["TextEditor", "edit_note"], ["Development", "code"], ["InstantMessaging", "forum"], ["Chat", "forum"], ["Email", "mail"], ["Game", "sports_esports"], ["Music", "music_note"], ["Video", "movie"], ["AudioVideo", "play_circle"], ["Graphics", "photo_library"], ["FileManager", "folder"], ["Office", "description"], ["Settings", "settings"], ["System", "settings_applications"]]

    // A window's application as a symbol, from its desktop entry.
    function app(appId: string): string {
        if (appId === "")
            return root.desktop;
        const entry = DesktopEntries.heuristicLookup(appId);
        const categories = entry ? entry.categories : [];
        for (const [name, icon] of root.categoryIcons) {
            if (categories.includes(name))
                return icon;
        }
        return root.window;
    }

    function battery(percent: real): string {
        if (percent >= 90)
            return root.batteryFull;
        if (percent >= 65)
            return root.batteryThreeQuarters;
        if (percent >= 40)
            return root.batteryHalf;
        if (percent >= 15)
            return root.batteryQuarter;
        return root.batteryEmpty;
    }

    function signal(strength: int): string {
        if (strength >= 75)
            return "signal_wifi_4_bar";
        if (strength >= 50)
            return "network_wifi_3_bar";
        if (strength >= 25)
            return "network_wifi_2_bar";
        return "network_wifi_1_bar";
    }

    function volume(level: real, mute: bool): string {
        if (mute)
            return root.volumeOff;
        if (level >= 0.5)
            return root.volumeHigh;
        return level > 0 ? root.volumeLow : root.volumeOff;
    }
}
