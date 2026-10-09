// The Settings app: a window of its own, floated and centred by Hyprland's
// rule on its class and title (config's 50-rules.lua), so the title must stay
// exactly `Settings`. A sidebar of the pages in Pages.qml by group, a search
// field that narrows it, and the current page beside it. Only the current
// page is instantiated: switching pages replaces it.
//
// Ui.settings owns whether it is open and Ui.settingsPage which page; closing
// the window by any route ends in Ui.closeSettings().

import QtQuick
import QtQuick.Layouts
import Quickshell
import qs.lib.components
import qs.lib.services
import qs.lib.settings.pages
import qs.services

FloatingWindow {
    id: root

    readonly property var current: Pages.find(Ui.settingsPage) ?? Pages.list[0]
    readonly property var shown: Pages.search(query.text)

    title: "Settings"
    visible: true
    implicitWidth: 1100
    implicitHeight: 720
    minimumSize: Qt.size(720, 480)
    color: "transparent"

    onClosed: Ui.closeSettings()

    Surface {
        anchors.fill: parent
        level: 0

        FocusScope {
            anchors.fill: parent
            focus: true

            Keys.onEscapePressed: Ui.closeSettings()

            RowLayout {
                anchors.fill: parent
                spacing: 0

                ColumnLayout {
                    // A layout inside a layout fills by default, and the page
                    // reports no implicit width, so this would take it all.
                    Layout.fillWidth: false
                    Layout.fillHeight: true
                    Layout.preferredWidth: Style.iconSize * 11
                    Layout.margins: Style.padding.larger
                    spacing: Style.spacing.small

                    Surface {
                        Layout.fillWidth: true
                        implicitHeight: Style.iconSize * 2

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Style.padding.normal
                            anchors.rightMargin: Style.padding.normal
                            spacing: Style.spacing.small

                            Glyph {
                                text: Icons.search
                                color: Theme.c.on_surface_dim
                            }

                            TextField {
                                id: query

                                Layout.fillWidth: true
                                color: "transparent"
                                placeholder: "Search"
                                focus: true

                                // First clears the search, then closes.
                                Keys.onEscapePressed: {
                                    if (query.text !== "")
                                        query.text = "";
                                    else
                                        Ui.closeSettings();
                                }
                                onAccepted: {
                                    if (root.shown.length > 0)
                                        Ui.settingsPage = root.shown[0].id;
                                }
                            }
                        }
                    }

                    Flickable {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        contentHeight: sidebar.implicitHeight
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds

                        ColumnLayout {
                            id: sidebar

                            width: parent.width
                            spacing: Style.spacing.small / 2

                            Repeater {
                                model: Pages.groups

                                ColumnLayout {
                                    id: group

                                    required property string modelData

                                    readonly property var pages: root.shown.filter(page => page.group === group.modelData)

                                    Layout.fillWidth: true
                                    visible: group.pages.length > 0
                                    spacing: Style.spacing.small / 2

                                    SectionHeader {
                                        text: group.modelData
                                    }

                                    Repeater {
                                        model: group.pages

                                        ListItem {
                                            required property var modelData

                                            Layout.fillWidth: true
                                            icon: modelData.icon
                                            title: modelData.title
                                            active: modelData.id === root.current.id
                                            onClicked: Ui.settingsPage = modelData.id
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                Surface {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.topMargin: Style.padding.larger
                    Layout.rightMargin: Style.padding.larger
                    Layout.bottomMargin: Style.padding.larger

                    Loader {
                        anchors.fill: parent
                        anchors.margins: Style.padding.small
                        source: root.current.source
                    }
                }
            }
        }
    }
}
