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
    // Whether it has been used: pressed inside. A used popout stays open
    // until a click outside or another bar item's popout, so typing a
    // password or dragging a slider past its edge does not close it.
    property bool popoutPinned: false

    function hoverPopout(name: string, item: Item, data: var): void {
        if (root.popoutItem !== item)
            root.popoutPinned = false;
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
        root.popout = "";
        root.popoutItem = null;
        root.popoutData = null;
        root.popoutHeld = false;
        root.popoutPinned = false;
    }
}
