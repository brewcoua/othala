pragma Singleton

// Installed applications, for the launcher.
//
// DesktopEntries watches the XDG application directories, so installing
// something makes it searchable without restarting the shell. Entries marked
// NoDisplay are hidden: they are helpers registered for MIME handling, not
// things to launch.

import QtQuick
import Quickshell

Singleton {
    id: root

    // The shell's own switcher, findable like an application. Shaped like a
    // DesktopEntry as far as score() and the launcher read one.
    readonly property var themes: ({
            "name": "Themes",
            "genericName": "Switch the desktop theme",
            "comment": "",
            "keywords": ["theme", "colours", "colors", "wallpaper"],
            "icon": "preferences-desktop-theme",
            "execute": () => Ui.show("switcher")
        })

    readonly property var all: {
        const list = [root.themes];
        for (const entry of DesktopEntries.applications.values) {
            if (!entry.noDisplay)
                list.push(entry);
        }
        list.sort((a, b) => a.name.localeCompare(b.name));
        return list;
    }

    // Score an entry against a query. Higher is better; zero means no match.
    //
    // A prefix of the name beats a word boundary inside it, which beats a
    // match in the generic name, comment or keywords. Without that ordering,
    // "fi" offers Firefox somewhere below every application whose description
    // happens to contain the word "file".
    function score(entry: var, needle: string): int {
        const name = entry.name.toLowerCase();
        if (name.startsWith(needle))
            return 100 - name.length;

        const at = name.indexOf(needle);
        if (at > 0 && name[at - 1] === " ")
            return 80 - name.length;
        if (at >= 0)
            return 60 - name.length;

        const generic = (entry.genericName || "").toLowerCase();
        if (generic.includes(needle))
            return 40;

        for (const keyword of entry.keywords) {
            if (keyword.toLowerCase().includes(needle))
                return 30;
        }

        if ((entry.comment || "").toLowerCase().includes(needle))
            return 20;

        return 0;
    }

    function search(query: string): var {
        const needle = query.trim().toLowerCase();
        if (needle.length === 0)
            return root.all;

        const scored = [];
        for (const entry of root.all) {
            const points = root.score(entry, needle);
            if (points > 0)
                scored.push({
                    "entry": entry,
                    "points": points
                });
        }
        scored.sort((a, b) => b.points - a.points || a.entry.name.localeCompare(b.entry.name));
        return scored.map(item => item.entry);
    }
}
