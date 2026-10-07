pragma Singleton

// The clipboard history, as cliphist records it (conf.d/60-autostart.lua),
// and the entries pinned above it.
//
// The history is read once per opening, not watched: it only changes while
// the panel is shut. Pictures are decoded to files under XDG_RUNTIME_DIR so
// the panel can show them; the directory goes with the session. Pins are
// kept as their text, not as cliphist ids, because copying the same text
// again gives it a new id, and they live in their own state file, apart
// from astral.json, whose only writer is Notifs.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    // [{ line, id, text, image, format, size }], newest first. `line` is
    // cliphist's own, which decode and delete take back; `image` is the
    // decoded picture's path, "" for text or until it is decoded.
    property var entries: []
    readonly property alias pins: state.pins

    readonly property string thumbs: Quickshell.env("XDG_RUNTIME_DIR") + "/astral/clipboard"

    // cliphist describes a picture as `[[ binary data 12 KiB png 200x200 ]]`.
    readonly property var binary: /^\[\[ binary data (.+) (\w+) (\d+x\d+) \]\]$/

    property real atX: 0
    property real atY: 0
    property int pending: 0

    // Reads the pointer and the history, then opens the panel there.
    function open(): void {
        root.pending = 2;
        cursor.running = true;
        list.running = true;
    }

    function toggle(): void {
        if (Ui.clipboard)
            Ui.closeAll();
        else
            root.open();
    }

    function settle(): void {
        if (--root.pending === 0)
            Ui.showClipboard(root.atX, root.atY);
    }

    // The line goes in as an argument, never into the script.
    function copy(entry: var): void {
        Quickshell.execDetached(["sh", "-c", "printf '%s' \"$1\" | cliphist decode | wl-copy", "sh", entry.line]);
    }

    function copyText(text: string): void {
        Quickshell.execDetached(["wl-copy", "--", text]);
    }

    function remove(entry: var): void {
        act.exec(["sh", "-c", "printf '%s' \"$1\" | cliphist delete && rm -f \"$2\"", "sh", entry.line, entry.image]);
    }

    // The history only: pins stay.
    function wipe(): void {
        act.exec(["sh", "-c", "cliphist wipe && rm -rf \"$1\"", "sh", root.thumbs]);
    }

    // The preview is cut short, so the full text is decoded first.
    function pin(entry: var): void {
        if (entry.format === "")
            pinning.exec(["cliphist", "decode", entry.id]);
    }

    function unpin(index: int): void {
        state.pins = Array.from(state.pins).filter((_, i) => i !== index);
    }

    Process {
        id: cursor

        command: ["hyprctl", "cursorpos", "-j"]
        stdout: StdioCollector {
            onStreamFinished: {
                const at = JSON.parse(this.text || "{}");
                root.atX = at.x ?? 0;
                root.atY = at.y ?? 0;
                root.settle();
            }
        }
    }

    Process {
        id: list

        command: ["cliphist", "list"]
        stdout: StdioCollector {
            onStreamFinished: {
                root.entries = this.text.split("\n").filter(line => line !== "").map(line => {
                    const tab = line.indexOf("\t");
                    const text = line.slice(tab + 1);
                    const picture = text.match(root.binary);
                    return {
                        "line": line,
                        "id": line.slice(0, tab),
                        "text": picture ? "" : text,
                        "format": picture ? picture[2] : "",
                        "size": picture ? picture[3] : "",
                        "image": ""
                    };
                });
                const pictures = root.entries.filter(e => e.format !== "").map(e => e.id + "." + e.format);
                if (pictures.length > 0)
                    decode.exec(["sh", "-c", "dir=$1; shift; mkdir -p \"$dir\" && for f in \"$@\"; do [ -s \"$dir/$f\" ] || cliphist decode \"${f%.*}\" > \"$dir/$f\"; done", "sh", root.thumbs].concat(pictures));
                if (root.pending > 0)
                    root.settle();
            }
        }
    }

    // Pictures show once all of them are on disk.
    Process {
        id: decode

        onExited: root.entries = root.entries.map(e => e.format === "" ? e : Object.assign({}, e, {
                    "image": root.thumbs + "/" + e.id + "." + e.format
                }))
    }

    Process {
        id: act

        onExited: list.running = true
    }

    Process {
        id: pinning

        stdout: StdioCollector {
            onStreamFinished: {
                const text = this.text;
                if (text !== "" && !Array.from(state.pins).includes(text))
                    state.pins = Array.from(state.pins).concat([text]);
            }
        }
    }

    FileView {
        path: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")) + "/othala/clipboard.json"
        printErrors: false
        // A missing file is the first run: write the defaults.
        onLoadFailed: error => {
            if (error === FileViewError.FileNotFound)
                this.writeAdapter();
        }
        onAdapterUpdated: this.writeAdapter()

        JsonAdapter {
            id: state

            property list<string> pins: []
        }
    }
}
