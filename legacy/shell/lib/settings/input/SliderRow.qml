// A setting on a slider: a title, the value in words and the slider under
// it. A change is committed on release: one write for a drag, not one per
// pixel (each write reloads Hyprland).

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.services

ColumnLayout {
    id: root

    property string icon: ""
    property string title: ""
    property real value: 0
    property real from: 0
    property real to: 1
    property real step: 1
    // The text under the title for a value.
    property var format: v => String(v)

    signal committed(real value)

    property real draft: 0
    // The draft stays up until the service reports the write, so the
    // handle does not jump back meanwhile.
    property bool dragging: false
    readonly property real shown: (root.dragging || settle.running) ? root.draft : root.value

    Layout.fillWidth: true
    spacing: 0

    onValueChanged: settle.stop()

    Timer {
        id: settle

        interval: 2000
    }

    ListItem {
        Layout.fillWidth: true
        icon: root.icon
        title: root.title
        subtitle: root.format(root.shown)
    }

    Slider {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        Layout.rightMargin: Style.padding.normal
        value: (root.shown - root.from) / (root.to - root.from)
        onMoved: v => {
            const raw = root.from + v * (root.to - root.from);
            root.draft = Number((Math.round(raw / root.step) * root.step).toFixed(3));
            root.dragging = true;
        }
        onReleased: {
            root.dragging = false;
            settle.restart();
            root.committed(root.draft);
        }
    }
}
