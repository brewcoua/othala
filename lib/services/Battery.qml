pragma Singleton

// The battery, if there is one.
//
// UPower's display device aggregates every power supply into the single
// figure a bar wants. On a desktop it reports no battery, and `present` is
// false, which is how the bar decides not to draw the module at all.

import QtQuick
import Quickshell
import Quickshell.Services.UPower

Singleton {
    id: root

    readonly property var device: UPower.displayDevice
    readonly property bool present: root.device !== null && root.device.isPresent && root.device.isLaptopBattery

    readonly property real percentage: root.present ? root.device.percentage : 0
    readonly property bool charging: root.present && root.device.state === UPowerDeviceState.Charging
    readonly property bool full: root.present && root.device.state === UPowerDeviceState.FullyCharged
    readonly property bool onBattery: UPower.onBattery

    readonly property bool low: root.present && !root.charging && root.percentage <= 20
    readonly property bool critical: root.present && !root.charging && root.percentage <= 10

    // Seconds until empty while discharging, until full while charging. Zero
    // when UPower has not worked it out yet, which it reports as 0 rather than
    // as an error.
    readonly property real seconds: {
        if (!root.present)
            return 0;
        return root.charging ? root.device.timeToFull : root.device.timeToEmpty;
    }

    function timeText(): string {
        if (root.seconds <= 0)
            return "";
        const total = Math.round(root.seconds / 60);
        const h = Math.floor(total / 60);
        const m = total % 60;
        return h > 0 ? (h + "h " + m + "m") : (m + "m");
    }
}
