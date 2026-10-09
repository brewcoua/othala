// A searchable list of timezones. `zones` is the full list; a click on one
// emits `picked`.

import QtQuick
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.lib.settings.network
import qs.services

ColumnLayout {
    id: root

    property var zones: []
    property string current: ""

    signal picked(string zone)

    spacing: Style.spacing.small

    readonly property var shown: {
        const needle = search.text.trim().toLowerCase().replace(/ /g, "_");
        return needle === "" ? root.zones : root.zones.filter(z => z.toLowerCase().includes(needle));
    }

    Field {
        id: search

        Layout.fillWidth: true
        placeholder: "Search timezones"
    }

    ListView {
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, Style.iconSize * 12)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.shown

        delegate: ListItem {
            required property string modelData

            width: ListView.view.width
            title: modelData.replace(/_/g, " ")
            active: modelData === root.current
            onClicked: root.picked(modelData)
        }
    }

    StyledText {
        visible: root.zones.length === 0
        text: "Loading..."
        color: Theme.c.on_surface_dim
    }
}
