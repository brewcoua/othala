// One font setting (`fonts.ui` or `fonts.mono`): the current family, and over
// every family the system has, filtered by what is typed. A click sets it.

import QtQuick
import QtQuick.Layouts
import qs.lib
import qs.lib.components
import qs.lib.services
import qs.services

ColumnLayout {
    id: root

    property string title: ""
    property string icon: ""
    property string key: ""
    property string current: ""
    property bool open: false

    readonly property var families: Qt.fontFamilies()
    readonly property var shown: root.families.filter(f => Util.matches(f, filter.text.trim().toLowerCase()))

    spacing: Style.spacing.small

    ListItem {
        Layout.fillWidth: true
        icon: root.icon
        title: root.title
        subtitle: root.current
        onClicked: root.open = !root.open

        Glyph {
            text: root.open ? Icons.collapse : Icons.expand
            color: Theme.c.on_surface_dim
        }
    }

    TextField {
        id: filter

        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        visible: root.open
        monospace: true
        placeholder: "Filter the " + root.families.length + " families"
    }

    ListView {
        Layout.fillWidth: true
        Layout.leftMargin: Style.padding.normal
        Layout.preferredHeight: Style.iconSize * 2 * 6
        visible: root.open
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.shown

        delegate: Rectangle {
            id: family

            required property string modelData

            width: ListView.view.width
            height: Style.iconSize * 2
            radius: Style.rounding.small
            color: family.modelData === root.current ? Theme.fade(Theme.c.primary, 0.16) : "transparent"

            StateLayer {
                onClicked: {
                    Appearance.set(root.key, family.modelData);
                    root.open = false;
                }
            }

            Text {
                anchors.fill: parent
                anchors.leftMargin: Style.padding.normal
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
                text: family.modelData
                color: Theme.c.on_surface
                font.family: family.modelData
                font.pixelSize: Theme.fontSize
            }
        }
    }
}
