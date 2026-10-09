pragma Singleton

// The image viewer (modules/viewer/ImageViewer.qml): which picture is open,
// and what can be done to it. `qs ipc -c astral call viewer open <path>` opens
// one; the astral-images desktop entry runs that, so it is what a picture
// opens in while astral is the shell.

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property string path: ""
    property bool open: false
    // A quarter turn at a time, for viewing; the file is left alone.
    property int rotation: 0
    // Whether the properties panel is out; it stays out from one picture to
    // the next.
    property bool details: false
    // What ImageMagick reads from the file's header, without decoding the
    // picture: { format, width, height, colorspace, depth, bytes, modified,
    // exif: { Tag: value } }. Empty until it has been read.
    property var info: ({})

    readonly property string name: root.path.slice(root.path.lastIndexOf("/") + 1)
    readonly property string folder: root.path.slice(0, root.path.lastIndexOf("/"))

    // What previous and next walk through; Qt reads all of them once
    // qt6-imageformats and kimageformats are installed.
    readonly property var extensions: ["png", "jpg", "jpeg", "gif", "webp", "bmp", "tif", "tiff", "svg", "avif", "heic", "heif", "jxl"]

    onPathChanged: {
        root.info = {};
        // The first frame only: an animation would print one block a frame.
        identify.exec(["magick", "identify", "-ping", "-format", "%m\\n%w\\n%h\\n%[colorspace]\\n%z\\n%B\\n%[date:modify]\\n%[EXIF:*]", root.path + "[0]"]);
    }

    function show(path: string): void {
        root.path = path.startsWith("file://") ? decodeURIComponent(path.slice(7)) : path;
        root.rotation = 0;
        root.open = true;
    }

    // A picture opened from outside: an open viewer is also brought forward,
    // to its workspace if it is on another. Not for previous and next, since
    // focusing a window moves the pointer onto it.
    function present(path: string): void {
        const raise = root.open;
        root.show(path);
        if (!raise)
            return;
        const win = Hypr.toplevels.values.find(t => Hypr.appId(t) === "org.quickshell" && t.title.endsWith(" — Images"));
        if (win)
            Hypr.focusWindow(win.address);
    }

    function close(): void {
        root.open = false;
    }

    // The folder in the file manager, the picture selected.
    function reveal(): void {
        Quickshell.execDetached(["dbus-send", "--session", "--type=method_call", "--dest=org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1.ShowItems", "array:string:file://" + root.path, "string:"]);
    }

    // wl-copy works the type out from the content.
    function copy(): void {
        Quickshell.execDetached(["sh", "-c", "wl-copy < \"$1\"", "sh", root.path]);
    }

    function trash(path: string): void {
        Quickshell.execDetached(["gio", "trash", "--", path]);
    }

    Process {
        id: identify

        stdout: StdioCollector {
            onStreamFinished: {
                const lines = this.text.split("\n");
                if (lines.length < 7)
                    return;
                const exif = {};
                for (const line of lines.slice(7)) {
                    const eq = line.indexOf("=");
                    if (line.startsWith("exif:") && eq > 0)
                        exif[line.slice(5, eq)] = line.slice(eq + 1).trim();
                }
                root.info = {
                    "format": lines[0],
                    "width": Number(lines[1]),
                    "height": Number(lines[2]),
                    "colorspace": lines[3],
                    "depth": Number(lines[4]),
                    "bytes": Number(lines[5]),
                    "modified": lines[6],
                    "exif": exif
                };
            }
        }
    }
}
