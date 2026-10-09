pragma Singleton

// A warmer screen at night: hyprsunset runs while this is on, and its
// gamma goes with it when it is stopped.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property bool enabled: false
    property int temperature: 4000

    Process {
        running: root.enabled
        command: ["hyprsunset", "--temperature", String(root.temperature)]
    }
}
