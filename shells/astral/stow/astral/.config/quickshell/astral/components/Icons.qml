pragma Singleton

// Icons, by name: Material Symbols ligatures, drawn by components/Glyph.qml.
//
// A ligature is the icon's name typed in the icon font, which the font itself
// turns into the symbol. Naming one here is not naming a colour, a radius or
// a font, so it does not breach the tracked-configuration rule.

import QtQuick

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
    readonly property string check: "check"
    readonly property string undo: "undo"
    readonly property string refresh: "refresh"

    readonly property string play: "play_arrow"
    readonly property string pause: "pause"
    readonly property string next: "skip_next"
    readonly property string previous: "skip_previous"

    readonly property string cpu: "memory"
    readonly property string ram: "memory_alt"
    readonly property string disk: "hard_drive"
    readonly property string music: "music_note"

    readonly property string lock: "lock"
    readonly property string logout: "logout"
    readonly property string suspend: "bedtime"
    readonly property string reboot: "restart_alt"
    readonly property string power: "power_settings_new"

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

    function volume(level: real, mute: bool): string {
        if (mute)
            return root.volumeOff;
        if (level >= 0.5)
            return root.volumeHigh;
        return level > 0 ? root.volumeLow : root.volumeOff;
    }
}
