// What every page of the Settings app is built on: its title, then a
// scrolling column for the page's own content (`content`).
//
// A long page splits into `tabs`, [id, title] pairs shown as chips under the
// title; the page shows each part only while `tab` is its id. Ui.settingsPage
// names a tab as "<page>/<tab>", so the launcher, the bar and IPC can open
// one; without a tab, or with an unknown one, the first is shown.

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import qs.lib.components
import qs.lib.services
import qs.services

Flickable {
    id: root

    property string title: ""
    property var tabs: []

    readonly property string tab: {
        const asked = Ui.settingsPage.split("/")[1] ?? "";
        return root.tabs.some(entry => entry[0] === asked) ? asked : (root.tabs[0]?.[0] ?? "");
    }

    // The content column's width. Set from the page, not by a layout, so
    // something sized from it cannot feed back into it.
    readonly property real span: column.width

    default property alias content: column.data

    contentWidth: width
    contentHeight: column.implicitHeight + 2 * Style.padding.larger
    boundsBehavior: Flickable.StopAtBounds
    clip: true

    onTabChanged: root.contentY = 0

    // Hidden while everything fits (AsNeeded); dim until hovered or dragged.
    QQC.ScrollBar.vertical: QQC.ScrollBar {
        id: bar

        policy: QQC.ScrollBar.AsNeeded

        contentItem: Rectangle {
            implicitWidth: Style.padding.small
            radius: width / 2
            color: Theme.c.on_surface_dim
            opacity: bar.active ? 0.8 : 0.3

            Behavior on opacity {
                Anim {}
            }
        }
    }

    ColumnLayout {
        id: column

        x: Style.padding.larger
        y: Style.padding.larger
        width: root.width - 2 * Style.padding.larger
        spacing: Style.spacing.normal

        StyledText {
            text: root.title
            font.pixelSize: Theme.fontSize * 1.5
            font.bold: true
        }

        Flow {
            Layout.fillWidth: true
            visible: root.tabs.length > 0
            spacing: Style.spacing.small

            Repeater {
                model: root.tabs

                Chip {
                    required property var modelData

                    text: modelData[1]
                    selected: modelData[0] === root.tab
                    onClicked: Ui.settingsPage = Ui.settingsPage.split("/")[0] + "/" + modelData[0]
                }
            }
        }
    }
}
