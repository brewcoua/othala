pragma Singleton

// Screenshots and screen recordings, picked in the capture overlay
// (modules/capture/CaptureOverlay.qml).
//
// Opening freezes every monitor first, with grim, so a screenshot shows the
// screen as it was when the key was pressed, menus and tooltips included;
// the overlay draws those frames and a screenshot is cropped from them.
// A recording is of the live screen instead, by gpu-screen-recorder, and
// starts only once the overlay has gone. The recorder is this process's
// child, so it stops with the shell.

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

Singleton {
    id: root

    // "region", "window" or "screen".
    property string mode: "region"
    property bool video: false
    readonly property alias desktopAudio: state.desktopAudio
    readonly property alias mic: state.mic

    readonly property bool recording: recorder.running
    property date startedAt: new Date()
    property string file: ""

    readonly property string frames: Quickshell.env("XDG_RUNTIME_DIR") + "/astral/capture"
    readonly property string pictures: Quickshell.env("HOME") + "/Pictures/Screenshots"
    readonly property string videos: Quickshell.env("HOME") + "/Videos/Recordings"

    // Ends a script that saved "$f": notifies, and a click on the
    // notification shows the file in the file manager, selected.
    readonly property string announce: "act=$(notify-send -a \"$app\" -i \"$icon\" -A 'default=Show in folder' \"$summary\" \"$f\") && [ \"$act\" = default ] && dbus-send --session --type=method_call --dest=org.freedesktop.FileManager1 /org/freedesktop/FileManager1 org.freedesktop.FileManager1.ShowItems array:string:\"file://$f\" string:"

    function frame(screen: var): string {
        return root.frames + "/" + screen.name + ".png";
    }

    function setDesktopAudio(on: bool): void {
        state.desktopAudio = on;
    }

    function setMic(on: bool): void {
        state.mic = on;
    }

    // Print: stops a recording, else opens or closes the overlay.
    function toggle(): void {
        if (root.recording)
            root.stop();
        else if (Ui.capture)
            Ui.closeAll();
        else
            root.open();
    }

    function open(): void {
        Ui.closeAll();
        // Window positions are only read on a refresh (services/Hypr.qml).
        Hyprland.refreshToplevels();
        freeze.exec(["sh", "-c", "dir=$1; shift; mkdir -p \"$dir\" && for o in \"$@\"; do grim -o \"$o\" \"$dir/$o.png\" || exit 1; done", "sh", root.frames].concat(Quickshell.screens.map(s => s.name)));
    }

    function stamp(): string {
        return Qt.formatDateTime(new Date(), "yyyy-MM-dd_HH-mm-ss");
    }

    // `rect` in the screen's own coordinates; `scale` is the frame's pixels
    // to those.
    function shoot(screen: var, rect: rect, scale: real): void {
        Ui.closeAll();
        const r = n => Math.round(n * scale);
        const geometry = r(rect.width) + "x" + r(rect.height) + "+" + r(rect.x) + "+" + r(rect.y);
        const file = root.pictures + "/Screenshot_" + root.stamp() + ".png";
        Quickshell.execDetached(["sh", "-c", "f=$3 app=Screenshot icon=$3 summary='Screenshot saved'; mkdir -p \"$(dirname \"$f\")\" && magick \"$1\" -crop \"$2\" +repage \"$f\" && wl-copy --type image/png < \"$f\" && " + root.announce, "sh", root.frame(screen), geometry, file]);
    }

    function record(screen: var, rect: rect, whole: bool): void {
        Ui.closeAll();
        root.file = root.videos + "/Recording_" + root.stamp() + ".mp4";
        const target = whole ? ["-w", screen.name] : ["-w", "region", "-region", Math.round(rect.width) + "x" + Math.round(rect.height) + "+" + Math.round(screen.x + rect.x) + "+" + Math.round(screen.y + rect.y)];
        const sources = [root.desktopAudio ? "default_output" : "", root.mic ? "default_input" : ""].filter(s => s !== "");
        const audio = sources.length > 0 ? ["-a", sources.join("|")] : [];
        recorder.command = ["gpu-screen-recorder"].concat(target, audio, ["-c", "mp4", "-f", "60", "-o", root.file]);
        // Once the overlay has gone, so it is not in the first frames.
        settle.restart();
    }

    function stop(): void {
        recorder.signal(2);
    }

    Process {
        id: freeze

        onExited: code => {
            if (code === 0)
                Ui.showCapture();
        }
    }

    Timer {
        id: settle

        interval: 300
        onTriggered: {
            Quickshell.execDetached(["mkdir", "-p", root.videos]);
            root.startedAt = new Date();
            recorder.running = true;
        }
    }

    Process {
        id: recorder

        stderr: StdioCollector {
            id: recorderErrors
        }
        onExited: code => {
            if (code === 0)
                Quickshell.execDetached(["sh", "-c", "f=$1 app=Recording icon=video-x-generic summary='Recording saved'; " + root.announce, "sh", root.file]);
            else
                Quickshell.execDetached(["notify-send", "-a", "Recording", "-u", "critical", "Recording failed", recorderErrors.text.trim().split("\n").slice(-3).join("\n")]);
        }
    }

    FileView {
        path: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")) + "/othala/capture.json"
        printErrors: false
        // A missing file is the first run: write the defaults.
        onLoadFailed: error => {
            if (error === FileViewError.FileNotFound)
                this.writeAdapter();
        }
        onAdapterUpdated: this.writeAdapter()

        JsonAdapter {
            id: state

            property bool desktopAudio: false
            property bool mic: false
        }
    }
}
