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
    property bool switcher: false
    property bool dashboard: false
    property bool utilities: false

    readonly property bool anyOpen: root.launcher || root.centre || root.session || root.switcher || root.dashboard || root.utilities

    function closeAll(): void {
        root.launcher = false;
        root.centre = false;
        root.session = false;
        root.switcher = false;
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
}
