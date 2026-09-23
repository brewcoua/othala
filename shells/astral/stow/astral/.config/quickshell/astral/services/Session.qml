pragma Singleton

// Ending the session, in its several senses.
//
// Lock is a property rather than a command: the lock surface lives in this
// shell (modules/lock), so locking is a state change, not a process to spawn.
// Everything else hands off to systemd or to Hyprland.

import QtQuick
import Quickshell
import qs.services

Singleton {
    id: root

    property bool locked: false

    function lock(): void {
        // Nothing may stay open behind the lock surface: an overlay with
        // keyboard focus would keep taking keystrokes underneath it.
        Ui.closeAll();
        root.locked = true;
    }

    function unlock(): void {
        root.locked = false;
    }

    function logout(): void {
        Hypr.exit();
    }

    function suspend(): void {
        root.lock();
        Quickshell.execDetached(["systemctl", "suspend"]);
    }

    function reboot(): void {
        Quickshell.execDetached(["systemctl", "reboot"]);
    }

    function poweroff(): void {
        Quickshell.execDetached(["systemctl", "poweroff"]);
    }
}
