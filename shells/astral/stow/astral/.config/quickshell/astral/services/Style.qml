pragma Singleton

// What astral derives from the theme's raw state (lib Theme): spacing,
// rounding, icon and font scales, the frame and the motion. Everything the
// shell measures itself against is here.

import QtQuick
import qs.lib
import qs.lib.services

QtObject {
    id: root

    // Derived spacing: density and font size move the whole layout together.
    readonly property int pad: Theme.compact ? 4 : 8
    readonly property int barSize: Math.round(Theme.fontSize * (Theme.compact ? 2.1 : 2.6)) + 2 * root.pad
    readonly property int iconSize: Math.round(Theme.fontSize * (Theme.compact ? 1.35 : 1.65))

    // The side the bar sits on (Settings.bar.edge).
    readonly property string edge: Settings.bar.edge
    readonly property bool vertical: root.edge === "left" || root.edge === "right"

    // The frame around the screen (modules/drawers): this thick on every
    // side but the bar's, where it is the bar on a monitor that has one.
    readonly property int frame: Math.max(2, Theme.gap)

    // What a side takes from the screen. The short bar's edge (Theme.miniEdge)
    // takes the frame and the bar's depth, though only the short bar itself
    // is drawn that deep.
    function inset(side: string, screen: var): int {
        if (side === Theme.miniEdge(screen))
            return root.frame + root.barSize;
        return side === root.edge && Theme.hasBar(screen) ? root.barSize : root.frame;
    }

    // What a side's frame draws: the thin frame on the short bar's edge.
    function frameInset(side: string, screen: var): int {
        return side === Theme.miniEdge(screen) ? root.frame : root.inset(side, screen);
    }

    // Scales for the redesigned surfaces. The steps keep caelestia's
    // proportions but are measured from the theme: `radius` is the largest
    // rounding, density scales spacing and padding, and `fonts.size` is the
    // body size the others step away from.
    readonly property real unit: Theme.compact ? 0.75 : 1
    readonly property var rounding: ({
            "small": Math.round(Theme.radius * 0.5),
            "normal": Math.round(Theme.radius * 0.7),
            "large": Theme.radius,
            "full": 1000
        })
    readonly property var spacing: ({
            "small": Math.round(7 * root.unit),
            "smaller": Math.round(10 * root.unit),
            "normal": Math.round(12 * root.unit),
            "larger": Math.round(15 * root.unit),
            "large": Math.round(20 * root.unit)
        })
    readonly property var padding: ({
            "small": Math.round(5 * root.unit),
            "smaller": Math.round(7 * root.unit),
            "normal": Math.round(10 * root.unit),
            "larger": Math.round(12 * root.unit),
            "large": Math.round(15 * root.unit)
        })
    // Every icon is one of these sizes, never a multiple picked on the spot,
    // so icons side by side match. `ink` is how much of that box a Material
    // Symbol actually draws: they sit in a 24-unit square with 2 units of
    // margin all round. A picture or a text-font mark (Mark.qml) is sized to
    // the ink, not the box, to look the same size as the symbols beside it.
    readonly property var iconSizes: ({
            "small": Math.round(root.iconSize * 0.75),
            "normal": root.iconSize,
            "larger": Math.round(root.iconSize * 1.5),
            "large": root.iconSize * 2,
            "extraLarge": root.iconSize * 3
        })

    function ink(size: real): int {
        return Math.round(size * 20 / 24);
    }

    readonly property var fontSizes: ({
            "small": Theme.fontSize - 2,
            "smaller": Theme.fontSize - 1,
            "normal": Theme.fontSize,
            "larger": Theme.fontSize + 2,
            "large": Theme.fontSize + 5,
            "extraLarge": Math.round(Theme.fontSize * 2.15)
        })

    // Material 3 motion: durations in ms and cubic bezier control points, for
    // easing.bezierCurve (lib/components/Anim.qml, lib/components/CAnim.qml).
    readonly property var anim: ({
            "durations": {
                "small": 200,
                "normal": 400,
                "large": 600,
                "extraLarge": 1000,
                "expressiveFast": 350,
                "expressiveDefault": 500,
                "expressiveSlow": 650
            },
            "curves": {
                "emphasized": [0.05, 0, 2 / 15, 0.06, 1 / 6, 0.4, 5 / 24, 0.82, 0.25, 1, 1, 1],
                "emphasizedAccel": [0.3, 0, 0.8, 0.15, 1, 1],
                "emphasizedDecel": [0.05, 0.7, 0.1, 1, 1, 1],
                "standard": [0.2, 0, 0, 1, 1, 1],
                "standardAccel": [0.3, 0, 1, 1, 1, 1],
                "standardDecel": [0, 0, 0, 1, 1, 1],
                "expressiveFastSpatial": [0.42, 1.67, 0.21, 0.9, 1, 1],
                "expressiveDefaultSpatial": [0.38, 1.21, 0.22, 1, 1, 1],
                "expressiveSlowSpatial": [0.39, 1.29, 0.35, 0.98, 1, 1],
                "expressiveEffects": [0.34, 0.8, 0.34, 1, 1, 1]
            }
        })

    // The icon font belongs to the shell, not to the theme: icons are named by
    // Material Symbols ligature (lib/components/Icons.qml), so no other family
    // could draw them. Packaged with the shell in packages/shell-astral.json.
    readonly property string iconFont: "Material Symbols Rounded"

    // Radius for something nested inside a surface that already has one.
    function innerRadius(): int {
        return Math.max(0, Theme.radius - root.pad / 2);
    }
}
