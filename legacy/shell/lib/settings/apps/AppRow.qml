// One kind of file or link and the application that opens it. Clicking the
// row lists the installed applications that handle every one of its types;
// picking one makes it the default for all of them.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    property string icon: ""
    property string title: ""
    // The MIME types the default is set for. The first one is read back.
    property var mimes: []
    // MIME type -> desktop file ids, from the mimeinfo caches.
    property var index: ({})

    property string current: ""
    property bool open: false
    property string error: ""

    readonly property var candidates: {
        let ids = root.index[root.mimes[0]] ?? [];
        for (const mime of root.mimes.slice(1)) {
            const have = root.index[mime] ?? [];
            ids = ids.filter(id => have.includes(id));
        }
        return ids.map(id => DesktopEntries.byId(id)).filter(e => e && !e.noDisplay);
    }

    readonly property var currentEntry: DesktopEntries.byId(root.current.replace(/\.desktop$/, ""))

    function read(): void {
        query.exec(["xdg-mime", "query", "default", root.mimes[0]]);
    }

    Layout.fillWidth: true
    spacing: 0

    Component.onCompleted: root.read()

    Process {
        id: query

        stdout: StdioCollector {
            id: queried
        }

        onExited: root.current = queried.text.trim()
    }

    Process {
        id: apply

        stderr: StdioCollector {
            id: failures
        }

        onExited: code => {
            root.error = code === 0 ? "" : failures.text.trim();
            root.read();
        }
    }

    ListItem {
        Layout.fillWidth: true
        icon: root.icon
        title: root.title
        subtitle: root.current === "" ? "None" : (root.currentEntry?.name ?? root.current)
        onClicked: root.open = !root.open

        Glyph {
            text: root.open ? Icons.collapse : Icons.expand
        }
    }

    Repeater {
        model: root.open ? root.candidates : []

        ListItem {
            required property var modelData

            Layout.fillWidth: true
            Layout.leftMargin: Style.padding.larger
            title: modelData.name
            subtitle: modelData.comment
            active: modelData.id + ".desktop" === root.current
            onClicked: apply.exec(["xdg-mime", "default", modelData.id + ".desktop"].concat(root.mimes))
        }
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.larger
        visible: root.open && root.candidates.length === 0
        text: "No installed application handles this."
        color: Theme.c.on_surface_dim
    }

    StyledText {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.larger
        visible: root.error !== ""
        text: root.error
        wrapMode: Text.Wrap
        color: Theme.c.error
    }
}
