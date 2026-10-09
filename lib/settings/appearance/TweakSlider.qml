// A number the CLI overrides (`theme set <key>`), as a slider. Dragging
// previews it through Theme.preview, which repaints the shell and Hyprland
// without writing anything; letting go runs one `theme set`. A key with no
// `path` (theme.json does not hold its effect) waits for the release without
// previewing.

import QtQuick
import qs.lib.components
import qs.lib.services
import qs.services

ListItem {
    id: root

    // The key `theme set` takes, and where theme.json holds its value.
    property string key: ""
    property string path: ""
    property real applied: 0
    property real from: 0
    property real to: 1
    property real step: 1
    property string suffix: ""

    // The dragged value, null while nothing is.
    property var draft: null
    readonly property real shown: root.draft ?? root.applied

    function drop(): void {
        if (root.draft !== null && root.path !== "")
            Theme.preview = null;
        root.draft = null;
    }

    function commit(): void {
        if (root.draft === root.applied)
            root.drop();
        else if (root.draft !== null)
            Appearance.set(root.key, root.draft, err => {
                if (err !== "")
                    root.drop();
            });
    }

    subtitle: root.shown + root.suffix

    // theme.json changing is the apply landing: the preview has done its job.
    Connections {
        target: Theme

        function onDataChanged(): void {
            root.drop();
        }
    }

    Component.onDestruction: root.drop()

    Slider {
        steps: Math.round((root.to - root.from) / root.step)
        value: (root.shown - root.from) / (root.to - root.from)
        onMoved: value => {
            const n = Math.round((root.from + Math.round(value * steps) * root.step) * 100) / 100;
            if (n === root.shown)
                return;
            root.draft = n;
            if (root.path !== "")
                Theme.preview = Appearance.patched({
                    [root.path]: n
                });
        }
        onReleased: root.commit()
    }
}
