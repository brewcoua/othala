// astral — othala's Quickshell desktop shell.
//
// Run as `qs -c astral`, which resolves to this file through
// ~/.config/quickshell/astral/shell.qml. The whole directory is a stow
// package (shells/astral/stow/astral), so the shell that runs is the shell in
// the repository, symlink for symlink.
//
// Everything visible is assembled here and nothing is configured here:
// colours, radii, fonts, opacity and bar contents all arrive from
// ~/.local/state/othala/theme.json through services/Theme.qml, live, without a
// restart. That is the whole point of the theme engine (SPECS.md §4.3).
//
// The IpcHandlers at the bottom are how Hyprland reaches the shell. A keybind
// runs `qs ipc -c astral call launcher toggle` — note that -c belongs to
// `ipc`, before `call`: Quickshell 0.3 rejects it after. `othala shell use`
// writes those commands into generated/hypr-shell.lua, so stow/hypr never
// learns which shell is running.
//
// `qs ipc -c astral show` lists every target and function below.

import Quickshell
import Quickshell.Io
import qs.lib.services
import qs.lib.settings
import qs.modules.capture
import qs.modules.drawers
import qs.modules.lock
import qs.modules.osd
import qs.modules.viewer
import qs.modules.wallpaper

ShellRoot {
    // Quickshell watches its own sources and reloads on change. The config is
    // a symlink farm into the repository, so editing a module in the checkout
    // repaints the running shell — which is the only way to iterate on it.
    settings.watchFiles: true

    // The frame, the bar and the panels that slide out of them — launcher,
    // toasts, session menu and the rest: one window per monitor, by way of
    // Variants.
    Drawers {}

    CaptureOverlay {}

    ImageViewer {}

    // Single-surface overlays. Each is hidden until something in services/Ui
    // or services/Session says otherwise, so instantiating them all up front
    // costs a hidden window apiece and buys an instant first open.
    Osd {}
    Lock {}
    WallpaperPreview {}

    // The Settings app, built when first opened and freed when closed.
    LazyLoader {
        active: Ui.settings

        SettingsWindow {}
    }

    IpcHandler {
        target: "notifications"

        function toggle(): void {
            Ui.toggle("centre");
        }

        function open(): void {
            Ui.show("centre");
        }

        function close(): void {
            Ui.closeAll();
        }

        // Dismiss everything still tracked, which is what the centre's own
        // "clear" button does.
        function clear(): void {
            Notifs.clear();
        }
    }

    IpcHandler {
        target: "dashboard"

        function toggle(): void {
            Ui.toggle("dashboard");
        }

        function open(): void {
            Ui.show("dashboard");
        }

        function close(): void {
            Ui.closeAll();
        }
    }

    IpcHandler {
        target: "displays"

        function toggle(): void {
            Ui.openSettings("displays");
        }

        function open(): void {
            Ui.openSettings("displays");
        }

        function close(): void {
            Ui.closeAll();
        }
    }

    IpcHandler {
        target: "settings"

        function toggle(): void {
            if (Ui.settings)
                Ui.closeSettings();
            else
                Ui.openSettings("");
        }

        function open(page: string): void {
            Ui.openSettings(page);
        }

        function close(): void {
            Ui.closeSettings();
        }
    }

    // The control centre, beside the focused monitor's bar.
    IpcHandler {
        target: "utilities"

        function toggle(): void {
            Ui.togglePopout("control", null, "", false);
        }

        function open(): void {
            Ui.showPopout("control", null, "", false);
        }

        function close(): void {
            Ui.closeAll();
        }
    }

    // Screenshots and recordings: `toggle` is Print, which also stops a
    // recording.
    IpcHandler {
        target: "capture"

        function toggle(): void {
            Capture.toggle();
        }

        function stop(): void {
            Capture.stop();
        }
    }

    // The image viewer, on a picture; the astral-images desktop entry
    // calls it with an absolute path.
    IpcHandler {
        target: "viewer"

        function open(path: string): void {
            Viewer.present(path);
        }
    }

    // The clipboard history, at the pointer.
    IpcHandler {
        target: "clipboard"

        function toggle(): void {
            Clipboard.toggle();
        }

        function open(): void {
            Clipboard.open();
        }

        function close(): void {
            Ui.closeAll();
        }
    }

    IpcHandler {
        target: "launcher"

        function toggle(): void {
            Ui.toggle("launcher");
        }

        function open(): void {
            Ui.show("launcher");
        }

        function close(): void {
            Ui.closeAll();
        }

        // The theme switcher: the launcher, open on `>theme `.
        function themes(): void {
            if (Ui.launcher)
                Ui.closeAll();
            else
                Ui.prompt(">theme ");
        }
    }

    // The control centre with the keyboard on its session actions.
    IpcHandler {
        target: "session"

        function toggle(): void {
            Ui.togglePopout("control", null, "", true);
        }

        function open(): void {
            Ui.showPopout("control", null, "", true);
        }

        function close(): void {
            Ui.closeAll();
        }
    }

    // Locking is exposed; unlocking deliberately is not. The only way out of
    // the lock screen is the pam stack.
    IpcHandler {
        target: "lock"

        function lock(): void {
            Session.lock();
        }
    }

    // The media keys route through here rather than straight to wpctl so that
    // the OSD sees the change. Steps match conf.d/40-binds.lua: 5% a press.
    IpcHandler {
        target: "audio"

        function raise(): void {
            Audio.addVolume(0.05);
        }

        function lower(): void {
            Audio.addVolume(-0.05);
        }

        function mute(): void {
            Audio.toggleMute();
        }

        function micMute(): void {
            Audio.toggleSourceMute();
        }
    }

    IpcHandler {
        target: "brightness"

        function raise(): void {
            Brightness.add(5);
        }

        function lower(): void {
            Brightness.add(-5);
        }
    }
}
