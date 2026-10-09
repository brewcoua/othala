pragma Singleton

// What is currently open.
//
// One place holds the visibility of every overlay so that opening one closes
// the others, and so that the IPC handler in shell.qml and the bar's own
// buttons drive exactly the same state. Nothing here closes because the
// pointer left: a click outside, Escape or the same click again does.

import QtQuick
import Quickshell

Singleton {
    id: root

    property bool launcher: false
    property bool centre: false
    property bool dashboard: false
    // The displays settings, centred on the focused monitor.
    property bool displays: false

    readonly property bool anyOpen: root.launcher || root.centre || root.dashboard || root.displays || root.clipboard || root.capture || root.popout !== ""

    function closeAll(): void {
        root.closePopout();
        root.launcher = false;
        root.centre = false;
        root.dashboard = false;
        root.displays = false;
        root.clipboard = false;
        root.capture = false;
    }

    function show(which: string): void {
        root.closeAll();
        root[which] = true;
    }

    function toggle(which: string): void {
        const wasOpen = root[which];
        root.closeAll();
        root[which] = !wasOpen;
    }

    // The Settings app. A window of its own rather than a layer drawer, so it
    // stays out of `anyOpen` and `closeAll`: those are about the overlays that
    // one click outside or Escape dismisses, and opening a drawer or the
    // launcher must not close the window behind it.
    property bool settings: false
    // Id of the page shown (Pages.qml); empty until one is asked for, and the
    // window then shows the first.
    property string settingsPage: ""

    // Opens the window, on `page` unless that is empty.
    function openSettings(page: string): void {
        if (page !== "")
            root.settingsPage = page;
        root.settings = true;
    }

    function closeSettings(): void {
        root.settings = false;
    }

    // What the launcher's field holds when it next opens, read once.
    property string launcherText: ""

    // Opens the launcher on a command, such as `>theme `.
    function prompt(text: string): void {
        root.closeAll();
        root.launcherText = text;
        root.launcher = true;
    }

    // The popout beside the bar (Popouts.qml). `popoutItem` is the bar item
    // it hangs from, which also says which monitor it is on; null when a key
    // opened it, and then it sits at the foot of the focused monitor's left
    // edge. `popoutData` is whatever that item passes, such as a tray item
    // or the control centre's page. `session` puts the keyboard on the
    // control centre's session actions, as the session key does.
    property string popout: ""
    property Item popoutItem: null
    property var popoutData: null
    property bool session: false

    function showPopout(name: string, item: Item, data: var, session: bool): void {
        root.closeAll();
        // `popout` last: setting it opens the popout, which reads the rest.
        root.session = session;
        root.popoutItem = item;
        root.popoutData = data;
        root.popout = name;
    }

    // The same request again closes it.
    function togglePopout(name: string, item: Item, data: var, session: bool): void {
        if (root.popout === name && root.popoutItem === item && root.popoutData === data && root.session === session)
            root.closeAll();
        else
            root.showPopout(name, item, data, session);
    }

    // The clipboard history, at `clipboardAt`: the pointer, in global
    // coordinates, which also says which monitor it is on.
    property bool clipboard: false
    property point clipboardAt: Qt.point(0, 0)

    function showClipboard(x: real, y: real): void {
        root.closeAll();
        // The flag last: setting it opens the panel, which reads the point.
        root.clipboardAt = Qt.point(x, y);
        root.clipboard = true;
    }

    // The capture overlay, over every monitor.
    property bool capture: false

    function showCapture(): void {
        root.closeAll();
        root.capture = true;
    }

    function closePopout(): void {
        root.session = false;
        root.popout = "";
        root.popoutItem = null;
        root.popoutData = null;
    }
}
