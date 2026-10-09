pragma Singleton

// Icons, by name: Material Symbols ligatures, drawn by Glyph.qml.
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
    readonly property string bellUnread: "notifications_active"
    readonly property string bellOff: "notifications_off"
    readonly property string search: "search"
    readonly property string close: "close"
    readonly property string warning: "warning"

    // Themes, in the launcher.
    readonly property string palette: "palette"
    readonly property string wallpaper: "wallpaper"
    readonly property string colours: "format_paint"
    readonly property string check: "check"
    readonly property string calendar: "calendar_month"
    readonly property string undo: "undo"
    readonly property string refresh: "refresh"
    readonly property string calculate: "calculate"

    readonly property string play: "play_arrow"
    readonly property string pause: "pause"
    readonly property string stop: "stop"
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
    readonly property string airplane: "flight"
    readonly property string gameMode: "sports_esports"
    readonly property string mic: "mic"
    readonly property string headphones: "headphones"
    readonly property string display: "monitor"
    readonly property string settings: "settings"
    readonly property string keyboard: "keyboard"
    readonly property string tune: "tune"
    readonly property string forward: "chevron_right"
    readonly property string expand: "expand_more"
    readonly property string collapse: "expand_less"
    readonly property string back: "arrow_back"
    readonly property string add: "add"
    readonly property string remove: "remove"
    readonly property string rotate: "rotate_right"
    readonly property string external: "open_in_new"
    readonly property string save: "save"
    readonly property string preset: "bookmarks"
    readonly property string secure: "lock"
    readonly property string powerSaver: "eco"
    readonly property string balanced: "balance"
    readonly property string performance: "speed"

    // The clipboard history.
    readonly property string pin: "keep"
    readonly property string unpin: "keep_off"
    readonly property string clearAll: "delete_sweep"

    // Capture.
    readonly property string region: "crop_free"
    readonly property string photo: "photo_camera"
    readonly property string video: "videocam"
    readonly property string record: "radio_button_checked"

    // The image viewer.
    readonly property string backward: "chevron_left"
    readonly property string zoomIn: "zoom_in"
    readonly property string zoomOut: "zoom_out"
    readonly property string fit: "fit_screen"
    readonly property string copy: "content_copy"
    readonly property string folder: "folder_open"
    readonly property string trash: "delete"
    readonly property string info: "info"

    // Default apps, and what a Bluetooth device is.
    readonly property string browser: "language"
    readonly property string mail: "mail"
    readonly property string textEditor: "edit_note"
    readonly property string terminal: "terminal"
    readonly property string pdf: "picture_as_pdf"
    readonly property string speaker: "speaker"
    readonly property string mouse: "mouse"
    readonly property string phone: "smartphone"
    readonly property string computer: "computer"
    readonly property string visibility: "visibility"

    readonly property string lock: "lock"
    readonly property string logout: "logout"
    readonly property string suspend: "bedtime"
    readonly property string reboot: "restart_alt"
    readonly property string power: "power_settings_new"

    // The bar's stand-in for an application: no window, the desktop.
    readonly property string desktop: "desktop_windows"
    readonly property string window: "web_asset"
    readonly property string special: "star"

    // The dashboard's tabs and what they show.
    readonly property string dashboard: "dashboard"
    readonly property string media: "queue_music"
    readonly property string monitoring: "monitoring"
    readonly property string workspaces: "grid_view"
    readonly property string forecast: "partly_cloudy_day"
    readonly property string person: "person"
    readonly property string cpu: "memory"
    readonly property string gpu: "developer_board"
    readonly property string ram: "memory_alt"
    readonly property string storage: "hard_drive"
    readonly property string temperature: "thermostat"
    readonly property string humidity: "humidity_percentage"
    readonly property string wind: "air"
    readonly property string rain: "water_drop"
    readonly property string sunrise: "wb_twilight"
    readonly property string sunset: "nights_stay"
    readonly property string location: "location_on"
    readonly property string shuffle: "shuffle"
    readonly property string repeat: "repeat"
    readonly property string repeatOne: "repeat_one"
    readonly property string raise: "flip_to_front"
    readonly property string swap: "swap_horiz"

    // A desktop entry's categories as one symbol, first match wins, so the
    // specific categories come before the broad ones they usually sit with.
    readonly property var categoryIcons: [["WebBrowser", root.browser], ["TerminalEmulator", root.terminal], ["IDE", "code"], ["TextEditor", root.textEditor], ["Development", "code"], ["InstantMessaging", "forum"], ["Chat", "forum"], ["Email", root.mail], ["Game", root.gameMode], ["Music", "music_note"], ["Video", "movie"], ["AudioVideo", "play_circle"], ["Graphics", "photo_library"], ["FileManager", root.folder], ["Office", "description"], ["Settings", "settings"], ["System", "settings_applications"]]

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

    // A WMO weather code (services/Weather.qml) as a symbol.
    function weather(code: int, day: bool): string {
        if (code <= 1)
            return day ? "clear_day" : "clear_night";
        if (code === 2)
            return day ? "partly_cloudy_day" : "partly_cloudy_night";
        if (code === 3)
            return "cloud";
        if (code <= 48)
            return "foggy";
        if (code <= 67 || (code >= 80 && code <= 82))
            return "rainy";
        if (code <= 86)
            return "weather_snowy";
        return "thunderstorm";
    }

    function volume(level: real, mute: bool): string {
        if (mute)
            return root.volumeOff;
        if (level >= 0.5)
            return root.volumeHigh;
        return level > 0 ? root.volumeLow : root.volumeOff;
    }
}
