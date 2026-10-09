pragma Singleton

// The input and idle settings the othala CLI keeps (`othala desktop`).
//
// `values` is the parsed `desktop show --json`: only the keys that are set,
// touchpad nested under input. Keys are dotted paths into it, such as
// "idle.lock". Nothing is read until a page calls refresh(), and every write
// that succeeds refreshes it.

import QtQuick
import Quickshell
import Quickshell.Io
import qs.lib

Singleton {
    id: root

    property var values: ({})

    // Set when a refresh is asked for while one is running: that one may
    // have read the files before the write that asked.
    property bool again: false

    function refresh(): void {
        if (show.running) {
            root.again = true;
            return;
        }
        show.running = true;
    }

    // The value at a dotted path, or `fallback` when it is not set.
    function get(path: string, fallback: var): var {
        let node = root.values;
        for (const part of path.split(".")) {
            if (node === null || typeof node !== "object" || !(part in node))
                return fallback;
            node = node[part];
        }
        return node;
    }

    // `pairs` maps dotted keys to values: { "idle.lock": 5 }.
    function set(pairs: var): void {
        const args = ["desktop", "set"];
        for (const key of Object.keys(pairs))
            args.push(key, String(pairs[key]));
        Othala.request(args, error => root.refresh());
    }

    function unset(keys: var): void {
        Othala.request(["desktop", "unset"].concat(keys), error => root.refresh());
    }

    Process {
        id: show

        command: [Othala.bin, "desktop", "show", "--json"]

        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    root.values = JSON.parse(text);
                } catch (e) {
                    console.warn("Desktop: unreadable `desktop show --json`: " + e);
                }
            }
        }

        onExited: {
            if (root.again) {
                root.again = false;
                show.running = true;
            }
        }
    }
}
