pragma Singleton

// Power profiles (power-profiles-daemon) and the idle inhibitor.
//
// Inhibiting idle holds a systemd inhibitor lock for as long as it is on,
// which hypridle honours; it ends with the process, so a crashed shell
// cannot leave the machine unable to sleep.

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.UPower

Singleton {
    id: root

    readonly property int profile: PowerProfiles.profile
    readonly property bool hasPerformance: PowerProfiles.hasPerformanceProfile

    property bool inhibitIdle: false

    function setProfile(value: int): void {
        PowerProfiles.profile = value;
    }

    Process {
        running: root.inhibitIdle
        command: ["systemd-inhibit", "--what=idle", "--who=astral", "--why=Kept awake from the shell", "sleep", "infinity"]
    }
}
