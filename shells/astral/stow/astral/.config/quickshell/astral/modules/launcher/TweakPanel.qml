// `>tweak`: every [overrides] key the launcher offers, one row each showing
// its value, edited as a draft (lib/launcher/Tweaks.qml). Left and Right
// change the selected row and the shell previews the draft as it grows;
// Enter hands all of it to the CLI at once, and closing the launcher drops
// it.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.lib.launcher
import qs.services
import qs.lib.components

Item {
    id: root

    required property Tweaks tweaks

    readonly property int rowHeight: Style.iconSize * 2 + Style.padding.small
    readonly property int headerHeight: Math.round(Theme.fontSize * 2.2)
    implicitHeight: list.height + Style.spacing.small + footer.implicitHeight

    Connections {
        target: root.tweaks

        function onSelectedChanged(): void {
            list.positionViewAtIndex(root.tweaks.selected, ListView.Contain);
        }
    }

    ListView {
        id: list

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top

        height: Math.max(root.rowHeight, Math.min(root.rowHeight * 9, root.tweaks.rows.length * root.rowHeight + root.tweaks.groups * root.headerHeight))
        clip: true
        model: root.tweaks.rows

        // A new model starts at the top.
        onModelChanged: Qt.callLater(list.positionViewAtIndex, root.tweaks.selected, ListView.Contain)

        delegate: Column {
            id: entry

            required property int index
            required property var modelData

            readonly property var value: entry.modelData.all ? undefined : root.tweaks.value(entry.modelData)
            readonly property var drafted: root.tweaks.draft[entry.modelData.key]

            width: list.width

            Item {
                width: entry.width
                height: root.tweaks.opens(entry.index) ? root.headerHeight : 0
                visible: height > 0

                SectionHeader {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    text: entry.modelData.group
                }
            }

            Rectangle {
                width: entry.width
                height: root.rowHeight
                radius: Style.rounding.normal
                color: root.tweaks.selected === entry.index ? Theme.layer(3) : "transparent"

                StateLayer {
                    onEntered: root.tweaks.selected = entry.index
                    onClicked: {
                        root.tweaks.selected = entry.index;
                        if (entry.modelData.all)
                            root.tweaks.commit();
                    }
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Style.padding.normal
                    anchors.rightMargin: Style.padding.normal
                    spacing: Style.spacing.normal

                    StyledText {
                        Layout.fillWidth: true
                        text: entry.modelData.label
                        elide: Text.ElideRight
                    }

                    StyledText {
                        visible: entry.drafted !== undefined
                        text: entry.drafted === null ? "theme's own on Enter" : root.tweaks.waits(entry.modelData) ? "applies on Enter" : "changed"
                        color: Theme.c.primary
                        font.pixelSize: Style.fontSizes.small
                    }

                    IconButton {
                        visible: !entry.modelData.all && Appearance.tweak(entry.modelData.key) !== undefined
                        icon: Icons.undo
                        onClicked: {
                            root.tweaks.selected = entry.index;
                            root.tweaks.reset();
                        }
                    }

                    Row {
                        visible: entry.modelData.options !== undefined
                        spacing: Style.spacing.small

                        Repeater {
                            model: entry.modelData.options ?? []

                            delegate: Chip {
                                id: chip

                                required property var modelData

                                text: chip.modelData[0]
                                selected: entry.value === chip.modelData[1]
                                onClicked: {
                                    root.tweaks.selected = entry.index;
                                    root.tweaks.put(entry.modelData, chip.modelData[1]);
                                }
                            }
                        }
                    }

                    Switch {
                        visible: !entry.modelData.all && entry.modelData.options === undefined && entry.modelData.step === undefined
                        checked: entry.value === true
                        onToggled: on => {
                            root.tweaks.selected = entry.index;
                            root.tweaks.put(entry.modelData, on);
                        }
                    }

                    RowLayout {
                        visible: entry.modelData.step !== undefined
                        spacing: Style.spacing.small

                        IconButton {
                            icon: Icons.remove
                            onClicked: {
                                root.tweaks.selected = entry.index;
                                root.tweaks.adjust(-1);
                            }
                        }

                        StyledText {
                            Layout.minimumWidth: Math.round(Theme.fontSize * 4)
                            horizontalAlignment: Text.AlignHCenter
                            text: entry.modelData.step !== undefined ? root.tweaks.label(entry.modelData, entry.value) : ""
                        }

                        IconButton {
                            icon: Icons.add
                            onClicked: {
                                root.tweaks.selected = entry.index;
                                root.tweaks.adjust(1);
                            }
                        }
                    }
                }
            }
        }

        StyledText {
            anchors.centerIn: parent
            visible: root.tweaks.rows.length === 0
            text: "Nothing matches"
            color: Theme.c.on_surface_dim
        }
    }

    StyledText {
        id: footer

        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: list.bottom
        anchors.topMargin: Style.spacing.small
        anchors.leftMargin: Style.padding.normal

        text: root.tweaks.count > 0 ? root.tweaks.count + (root.tweaks.count === 1 ? " change" : " changes") + " · Enter applies · Esc discards" : "Left and Right change the value · Delete goes back to the theme's own"
        color: Theme.c.on_surface_dim
        font.pixelSize: Style.fontSizes.small
        elide: Text.ElideRight
    }
}
