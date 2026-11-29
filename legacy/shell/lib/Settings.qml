pragma Singleton

// The shell's own settings, <Othala.configDir>/<shell>.json: where the bar
// sits, what it shows, density, the clock, notification limits and night
// light. The CLI neither reads nor writes it; a preset does not carry any of
// it.
//
// <shell> is the name of the config directory this shell runs from (`qs -c
// astral` runs ~/.config/quickshell/astral), so two shells installed side by
// side keep separate files. The file is written with the defaults below when
// missing and on every change, and watched, so editing it by hand applies.

import QtQuick
import Quickshell
import Quickshell.Io
import qs.lib

Singleton {
    id: root

    readonly property string shell: Quickshell.shellDir.split("/").filter(part => part !== "").pop()

    property alias bar: adapter.bar
    property alias density: adapter.density
    property alias clock24h: adapter.clock24h
    property alias notifications: adapter.notifications
    property alias nightLight: adapter.nightLight

    // Bar modules and status icons share `bar.hidden`; their ids differ.
    function isHidden(id: string): bool {
        return adapter.bar.hidden.includes(id);
    }

    function setHidden(id: string, hidden: bool): void {
        const rest = adapter.bar.hidden.filter(other => other !== id);
        adapter.bar.hidden = hidden ? rest.concat([id]) : rest;
    }

    FileView {
        path: Othala.configDir + "/" + root.shell + ".json"
        watchChanges: true
        printErrors: false

        onFileChanged: this.reload()
        // A missing file is the first run: write the defaults.
        onLoadFailed: error => {
            if (error === FileViewError.FileNotFound)
                this.writeAdapter();
        }
        onAdapterUpdated: this.writeAdapter()

        adapter: JsonAdapter {
            id: adapter

            property JsonObject bar: JsonObject {
                // left, right, top or bottom
                property string edge: "left"
                // "all", "primary" for the one `othala display primary` names,
                // or "split": the bar on the primary and `mini` on the others
                property string screens: "all"
                property list<string> modules: ["logo", "workspaces", "activeWindow", "tray", "mpris", "clock", "status", "power"]
                // The other screens' short bar under "split", on their edge
                // facing the primary
                property list<string> mini: ["workspaces"]
                // Module ids kept out of `modules` without losing their place
                property list<string> hidden: []
            }
            // "comfortable" or "compact"
            property string density: "comfortable"
            property bool clock24h: true
            property JsonObject notifications: JsonObject {
                // Milliseconds a normal toast stays up; low urgency gets
                // 4/7 of it and critical stays until dismissed
                property int timeout: 7000
                property int maxPopups: 4
                // Application names whose toasts are suppressed; their
                // notifications still reach the history
                property list<string> muted: []
            }
            property JsonObject nightLight: JsonObject {
                property bool enabled: false
                // Kelvin
                property int temperature: 4000
            }
        }
    }
}
