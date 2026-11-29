// Sound: the default output and input with their levels, then the volume of
// each application playing or recording.

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Services.Pipewire
import qs.lib.components
import qs.lib.services
import qs.lib.settings
import qs.services

SettingsPage {
    id: root

    title: "Sound"

    // Streams only report their volume while something holds them, and only
    // this page does.
    PwObjectTracker {
        objects: [...Audio.streams, ...Audio.recordings]
    }

    component Device: ColumnLayout {
        id: device

        property var nodes: []
        property var current: null
        property string icon: ""
        property bool muted: false
        property real volume: 0

        signal picked(var node)
        signal volumeMoved(real value)
        signal muteToggled

        Layout.fillWidth: true
        spacing: Style.spacing.small

        Repeater {
            model: device.nodes

            ListItem {
                required property var modelData

                Layout.fillWidth: true
                icon: device.icon
                title: Audio.label(modelData)
                active: modelData === device.current
                onClicked: device.picked(modelData)
            }
        }

        Slider {
            Layout.fillWidth: true
            enabled: device.current !== null && device.current.audio !== null
            icon: Icons.volume(device.volume, device.muted)
            value: device.muted ? 0 : device.volume
            onMoved: value => device.volumeMoved(value)
            onIconClicked: device.muteToggled()
        }
    }

    component Stream: ListItem {
        id: stream

        required property var modelData

        readonly property string iconName: stream.modelData.properties["application.icon-name"] ?? ""
        readonly property string media: stream.modelData.properties["media.name"] ?? ""

        Layout.fillWidth: true
        title: Audio.streamName(stream.modelData)
        subtitle: stream.media !== stream.title ? stream.media : ""
        // ListItem has no leading slot, so the app's own icon sits before the
        // slider and the row's glyph stands in only when it has none.
        icon: stream.iconName === "" ? Icons.volumeHigh : ""

        Image {
            visible: stream.iconName !== ""
            width: Style.iconSize
            height: Style.iconSize
            sourceSize: Qt.size(width, height)
            source: stream.iconName === "" ? "" : Quickshell.iconPath(stream.iconName, true)
        }

        Slider {
            width: Math.round(Theme.fontSize * 12)
            icon: Icons.volume(stream.modelData.audio.volume, stream.modelData.audio.muted)
            value: stream.modelData.audio.muted ? 0 : stream.modelData.audio.volume
            onMoved: value => Audio.setNodeVolume(stream.modelData, value)
            onIconClicked: stream.modelData.audio.muted = !stream.modelData.audio.muted
        }
    }

    SectionHeader {
        text: "Output"
    }

    Device {
        nodes: Audio.sinks
        current: Audio.sink
        icon: Icons.headphones
        muted: Audio.muted
        volume: Audio.volume
        onPicked: node => Audio.setSink(node)
        onVolumeMoved: value => Audio.setVolume(value)
        onMuteToggled: Audio.toggleMute()
    }

    SectionHeader {
        text: "Input"
    }

    Device {
        nodes: Audio.sources
        current: Audio.source
        icon: Icons.mic
        muted: Audio.sourceMuted
        volume: Audio.sourceVolume
        onPicked: node => Audio.setSource(node)
        onVolumeMoved: value => Audio.setSourceVolume(value)
        onMuteToggled: Audio.toggleSourceMute()
    }

    SectionHeader {
        text: "Applications"
    }

    Repeater {
        model: Audio.streams

        Stream {}
    }

    StyledText {
        visible: Audio.streams.length === 0
        Layout.leftMargin: Style.padding.normal
        text: "Nothing is playing"
        color: Theme.c.on_surface_dim
    }

    SectionHeader {
        visible: Audio.recordings.length > 0
        text: "Recording"
    }

    Repeater {
        model: Audio.recordings

        Stream {}
    }
}
