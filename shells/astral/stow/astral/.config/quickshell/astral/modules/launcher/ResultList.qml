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

    visible: !launcher.carousel && !launcher.tweaking
    height: Math.max(launcher.rowHeight, Math.min(launcher.results.length, launcher.rows) * launcher.rowHeight)
    clip: true
    verticalLayoutDirection: ListView.BottomToTop
    currentIndex: launcher.selected
    highlightMoveDuration: Style.anim.durations.small
    model: launcher.carousel ? [] : launcher.results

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

            ClippingRectangle {
                visible: row.modelData.image !== undefined
                implicitHeight: launcher.rowHeight - 2 * Style.padding.small
                implicitWidth: Math.round(implicitHeight * 16 / 9)
                radius: Style.rounding.small
                color: row.modelData.colors ? row.modelData.colors.surface : Theme.layer(2)

                Image {
                    anchors.fill: parent
                    fillMode: Image.PreserveAspectCrop
                    asynchronous: true
                    source: row.modelData.image ? "file://" + row.modelData.image : ""
                    sourceSize.height: parent.height
                }
            }

            Glyph {
                visible: row.modelData.icon !== undefined
                Layout.preferredWidth: Style.iconSizes.larger
                text: launcher.glyph(row.modelData.icon)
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

            Swatches {
                visible: row.modelData.colors !== undefined
                colors: row.modelData.colors ?? null
            }

            Glyph {
                visible: row.modelData.current === true
                text: Icons.check
                color: Theme.c.primary
            }
        }
    }

    EmptyState {
        launcher: list.launcher
    }
}
