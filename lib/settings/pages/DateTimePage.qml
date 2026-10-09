// Date and time: the clock, the timezone, automatic time over NTP, and the
// 24-hour setting. timedatectl does the work; changing the timezone or NTP
// asks polkit, which hyprpolkitagent answers with a prompt.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.lib
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.lib.settings.datetime
import qs.services

SettingsPage {
    id: root

    title: "Date & time"

    property string timezone: ""
    property bool ntp: false
    property bool picking: false
    property var zones: []
    property string error: ""

    function refresh(): void {
        show.exec(["timedatectl", "show", "-p", "Timezone", "-p", "NTP"]);
    }

    function openPicker(): void {
        root.picking = !root.picking;
        if (root.picking && root.zones.length === 0)
            list.exec(["timedatectl", "list-timezones"]);
    }

    Component.onCompleted: root.refresh()

    SystemClock {
        id: clock

        precision: SystemClock.Seconds
    }

    // One writer at a time; its stderr is the reason shown on failure.
    Process {
        id: write

        stderr: StdioCollector {
            id: writeErrors
        }

        onExited: code => {
            root.error = code === 0 ? "" : writeErrors.text.trim();
            if (code === 0)
                root.picking = false;
            root.refresh();
        }
    }

    Process {
        id: show

        stdout: StdioCollector {
            id: shown
        }

        onExited: {
            for (const line of shown.text.split("\n")) {
                if (line.startsWith("Timezone="))
                    root.timezone = line.slice(9);
                else if (line.startsWith("NTP="))
                    root.ntp = line.slice(4) === "yes";
            }
        }
    }

    Process {
        id: list

        stdout: StdioCollector {
            id: listed
        }

        onExited: root.zones = listed.text.split("\n").filter(z => z !== "")
    }

    SectionHeader {
        text: "Now"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.clock
        title: Qt.formatDateTime(clock.date, Settings.clock24h ? "HH:mm:ss" : "h:mm:ss AP")
        subtitle: Qt.formatDateTime(clock.date, "dddd, d MMMM yyyy")
    }

    SectionHeader {
        text: "Time"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.refresh
        title: "Set automatically"
        subtitle: "Keep the clock in sync over the network"
        onClicked: write.exec(["timedatectl", "set-ntp", root.ntp ? "false" : "true"])

        Switch {
            checked: root.ntp
            enabled: !write.running
            onToggled: on => write.exec(["timedatectl", "set-ntp", on ? "true" : "false"])
        }
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.clock
        title: "24-hour clock"
        onClicked: Settings.clock24h = !Settings.clock24h

        Switch {
            checked: Settings.clock24h
            onToggled: on => Settings.clock24h = on
        }
    }

    SectionHeader {
        text: "Timezone"
    }

    ListItem {
        Layout.fillWidth: true
        icon: Icons.region
        title: root.timezone === "" ? "Unknown" : root.timezone.replace(/_/g, " ")
        subtitle: write.running ? "Waiting for authorisation..." : ""
        onClicked: root.openPicker()

        Chip {
            text: root.picking ? "Close" : "Change"
            enabled: !write.running
            onClicked: root.openPicker()
        }
    }

    ZonePicker {
        Layout.fillWidth: true
        visible: root.picking
        zones: root.zones
        current: root.timezone
        onPicked: zone => write.exec(["timedatectl", "set-timezone", zone])
    }

    StyledText {
        Layout.fillWidth: true
        visible: root.error !== ""
        text: root.error
        wrapMode: Text.Wrap
        color: Theme.c.error
    }
}
