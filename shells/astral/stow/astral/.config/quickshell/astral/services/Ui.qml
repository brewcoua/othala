pragma Singleton

// What is currently open.
//
// One place holds the visibility of every overlay so that opening one closes
// the others, and so that the IPC handler in shell.qml and the bar's own
// buttons drive exactly the same state.

import QtQuick
import Quickshell

Singleton {
    id: root

    property bool launcher: false
    property bool centre: false
    property bool session: false
    property bool dashboard: false
    property bool utilities: false

    readonly property bool anyOpen: root.launcher || root.centre || root.session || root.dashboard || root.utilities

    function closeAll(): void {
        if (root.session)
            root.closePopout();
        root.launcher = false;
        root.centre = false;
        root.session = false;
        root.dashboard = false;
        root.utilities = false;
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

    // What the launcher's field holds when it next opens, read once.
    property string launcherText: ""

    // Opens the launcher on a command, such as `>theme `.
    function prompt(text: string): void {
        root.closeAll();
        root.launcherText = text;
        root.launcher = true;
    }

    // The bar's hover popouts. Not panels: they open beside whatever is open,
    // and close when the pointer has left both the bar item and the popout
    // (Drawers.qml). `popoutItem` is the bar item it hangs from, which also
    // says which monitor it is on; `popoutData` is whatever that item passes,
    // such as a tray item.
    property string popout: ""
    property Item popoutItem: null
    property var popoutData: null
    // Whether the pointer is on the bar item.
    property bool popoutHeld: false

    // `session` pins the power popout (PowerModule.qml); another popout
    // takes its place and unpins it.
    function hoverPopout(name: string, item: Item, data: var): void {
        root.session = root.session && name === "power";
        root.popout = name;
        root.popoutItem = item;
        root.popoutData = data;
        root.popoutHeld = true;
    }

    function leavePopout(item: Item): void {
        if (root.popoutItem === item)
            root.popoutHeld = false;
    }

    function closePopout(): void {
        root.session = false;
        root.popout = "";
        root.popoutItem = null;
        root.popoutData = null;
        root.popoutHeld = false;
    }
}
