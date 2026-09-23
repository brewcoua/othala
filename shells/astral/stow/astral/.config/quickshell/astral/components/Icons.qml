pragma Singleton

// Glyphs, by name.
//
// These are the Font Awesome 4 codepoints that every Nerd Font patch carries
// in the U+F000 private-use block, so they render in the look's monospace
// family (`ttf-meslo-nerd` in packages/base.json) with no extra icon font and
// no icon theme to keep in step with the colours.
//
// A codepoint is not a colour, a radius or a font name, so naming them here
// does not breach the tracked-configuration rule: the family they are drawn
// in still arrives from the look.

import QtQuick

QtObject {
    id: root

    readonly property string volumeHigh: ""
    readonly property string volumeLow: ""
    readonly property string volumeOff: ""
    readonly property string micOff: ""

    readonly property string batteryFull: ""
    readonly property string batteryThreeQuarters: ""
    readonly property string batteryHalf: ""
    readonly property string batteryQuarter: ""
    readonly property string batteryEmpty: ""
    readonly property string charging: ""

    readonly property string brightness: ""
    readonly property string clock: ""
    readonly property string bell: ""
    readonly property string search: ""
    readonly property string close: ""
    readonly property string warning: ""

    // The switcher.
    readonly property string palette: ""
    readonly property string check: ""
    readonly property string undo: ""
    readonly property string refresh: ""

    readonly property string play: ""
    readonly property string pause: ""
    readonly property string next: ""
    readonly property string previous: ""

    readonly property string lock: ""
    readonly property string logout: ""
    readonly property string suspend: ""
    readonly property string reboot: ""
    readonly property string power: ""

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
