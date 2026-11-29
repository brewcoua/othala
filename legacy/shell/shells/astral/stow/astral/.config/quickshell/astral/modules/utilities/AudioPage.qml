// Audio devices: which output and which input are the default.

import QtQuick
import QtQuick.Layouts
import qs.lib.services
import qs.services
import qs.lib.components

Flickable {
    id: root

    implicitHeight: content.implicitHeight
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    component Heading: StyledText {
        Layout.fillWidth: true
        Layout.topMargin: Style.spacing.small
        font.pixelSize: Style.fontSizes.small
        font.bold: true
        color: Theme.c.primary
    }

    ColumnLayout {
        id: content

        width: root.width
        spacing: Style.spacing.small

        Heading {
            text: "Output"
        }

        Repeater {
            model: Audio.sinks

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: Icons.headphones
                title: Audio.label(modelData)
                active: modelData === Audio.sink
                onClicked: Audio.setSink(modelData)
            }
        }

        Heading {
            text: "Input"
        }

        Repeater {
            model: Audio.sources

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: Icons.mic
                title: Audio.label(modelData)
                active: modelData === Audio.source
                onClicked: Audio.setSource(modelData)
            }
        }
    }
}
