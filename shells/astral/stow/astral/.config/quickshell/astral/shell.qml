// astral — othala's Quickshell desktop shell.
//
// Run as `qs -c astral`, which resolves to this file through
// ~/.config/quickshell/astral/shell.qml. The whole directory is a stow
// package (shells/astral/stow/astral), so the shell that runs is the shell in
// the repository, symlink for symlink.
//
// Everything visible is assembled here and nothing is configured here:
// colours, radii, fonts, opacity, bar edge and bar contents all arrive from
// ~/.local/state/othala/look.json through services/Look.qml, live, without a
// restart. That is the whole point of the look engine (SPECS.md §4.3).
//
// The IpcHandlers at the bottom are how Hyprland reaches the shell. A keybind
// runs `qs ipc call -c astral launcher toggle` — note that -c belongs to the
// subcommand, not to qs itself. `othala shell use` writes those commands into
// generated/hypr-shell.lua, so stow/hypr never learns which shell is running.
//
// `qs ipc show -c astral` lists every target and function below.

import Quickshell
import Quickshell.Io
import qs.services
import qs.modules.drawers
import qs.modules.launcher
import qs.modules.lock
import qs.modules.notifications
import qs.modules.osd
import qs.modules.session
import qs.modules.switcher

ShellRoot {
    // Quickshell watches its own sources and reloads on change. The config is
    // a symlink farm into the repository, so editing a module in the checkout
    // repaints the running shell — which is the only way to iterate on it.
    settings.watchFiles: true

    // The frame, the bar and the panels that slide out of them: one window
    // per monitor, by way of Variants.
    Drawers {}

    // Single-surface overlays. Each is hidden until something in services/Ui
    // or services/Session says otherwise, so instantiating them all up front
    // costs a hidden window apiece and buys an instant first open.
    Launcher {}
    SessionMenu {}
    Switcher {}
    Toasts {}
    Osd {}
    Lock {}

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
        target: "utilities"

        function toggle(): void {
            Ui.toggle("utilities");
        }

        function open(): void {
            Ui.show("utilities");
        }

        function close(): void {
            Ui.closeAll();
        }
    }

    IpcHandler {
        target: "switcher"

        function toggle(): void {
            Ui.toggle("switcher");
        }

        function open(): void {
            Ui.show("switcher");
        }

        function close(): void {
            Ui.closeAll();
        }
    }

    IpcHandler {
        target: "session"

        function toggle(): void {
            Ui.toggle("session");
        }

        function open(): void {
            Ui.show("session");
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
