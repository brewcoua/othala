pragma Singleton

// A warmer screen at night: hyprsunset runs while this is on, and its
// gamma goes with it when it is stopped. Kept in Settings.nightLight, so it
// is on again after a restart.

import QtQuick
import Quickshell
import Quickshell.Io
import qs.lib

Singleton {
    id: root

    property bool enabled: false
    property int temperature: 4000

    // Both ways: callers assign to the properties above, and Settings can
    // change under them (the file is watched).
    onEnabledChanged: Settings.nightLight.enabled = root.enabled
    onTemperatureChanged: {
        Settings.nightLight.temperature = root.temperature;
        // A running hyprsunset takes the new one over its socket; changing
        // the command of the running process would not reach it.
        if (sunset.running)
            Quickshell.execDetached(["hyprctl", "hyprsunset", "temperature", String(root.temperature)]);
    }

    Binding {
        target: root
        property: "enabled"
        value: Settings.nightLight.enabled
    }

    Binding {
        target: root
        property: "temperature"
        value: Settings.nightLight.temperature
    }

    Process {
        id: sunset

        running: root.enabled
        command: ["hyprsunset", "--temperature", String(root.temperature)]
    }
}
