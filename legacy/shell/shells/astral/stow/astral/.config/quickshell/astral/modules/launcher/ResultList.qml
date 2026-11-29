import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Widgets
import qs.lib.services
import qs.services
import qs.lib.components

ListView {
    id: list

    required property var launcher

    height: Math.max(launcher.rowHeight, Math.min(launcher.results.length, launcher.rows) * launcher.rowHeight)
    clip: true
    verticalLayoutDirection: ListView.BottomToTop
    currentIndex: launcher.selected
    highlightMoveDuration: Style.anim.durations.small
    model: launcher.results

    highlight: Rectangle {
        radius: Style.rounding.normal
        color: Theme.layer(3)
    }

    delegate: Item {
        id: row

        required property int index
        required property var modelData

        width: list.width
        height: launcher.rowHeight

        StateLayer {
            radius: Style.rounding.normal
            onEntered: launcher.selected = row.index
            onClicked: {
                launcher.selected = row.index;
                launcher.launch();
            }
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Style.padding.normal
            anchors.rightMargin: Style.padding.normal
            spacing: Style.spacing.normal

            IconImage {
                visible: row.modelData.app !== undefined
                implicitSize: Style.iconSizes.larger
                source: row.modelData.app !== undefined ? Quickshell.iconPath(row.modelData.app, "application-x-executable") : ""
            }

            Glyph {
                visible: row.modelData.icon !== undefined || row.modelData.glyph !== undefined
                Layout.preferredWidth: Style.iconSizes.larger
                text: row.modelData.glyph ?? launcher.glyph(row.modelData.icon)
                color: row.modelData.icon === "warning" ? Theme.c.warning : Theme.c.on_surface_dim
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0

                StyledText {
                    Layout.fillWidth: true
                    text: row.modelData.title
                }

                StyledText {
                    Layout.fillWidth: true
                    visible: text.length > 0
                    text: row.modelData.subtitle ?? ""
                    color: Theme.c.on_surface_dim
                    font.pixelSize: Style.fontSizes.small
                }
            }
        }
    }

    EmptyState {
        launcher: list.launcher
    }
}
